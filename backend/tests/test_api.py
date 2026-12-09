"""API tests: ownership, topics, tests, documents + tutor, quizzes, mastery and recommendations.

They use LLM_PROVIDER=fake, so no internet or API key is needed.
"""
import io
from datetime import timedelta

from app.extensions import db
from app.models.base import utc_now
from app.models.learning import MasteryEvent, ReviewSession
from app.models.quiz import QuizQuestion


def make_topic(client, title="Python", **extra):
    res = client.post("/api/topics", json={"title": title, **extra})
    assert res.status_code == 201
    return res.get_json()


# ------------------------------------------------------------ auth + ownership
def test_protected_routes_need_login(client):
    for path in ("/api/topics", "/api/mastery", "/api/recommendations", "/api/documents", "/api/quizzes"):
        assert client.get(path).status_code == 401


def test_user_b_cannot_touch_user_a_data(alice, bob):
    topic = make_topic(alice)
    tid = topic["$id"]
    assert bob.get(f"/api/topics/{tid}").status_code == 404
    assert bob.patch(f"/api/topics/{tid}", json={"title": "hacked"}).status_code == 404
    assert bob.delete(f"/api/topics/{tid}").status_code == 404
    assert bob.put(f"/api/topics/{tid}/notes", json={"notes": "x"}).status_code == 404
    assert bob.post(f"/api/topics/{tid}/tests", json={}).status_code == 404
    assert bob.get("/api/topics").get_json()["total"] == 0
    assert alice.get(f"/api/topics/{tid}").get_json()["title"] == "Python"


# ------------------------------------------------------------ topics + notes + spaced repetition
def test_topic_crud_search_and_notes(alice):
    t = make_topic(alice, "Machine Learning")
    make_topic(alice, "Cooking")
    assert alice.get("/api/topics").get_json()["total"] == 2
    found = alice.get("/api/topics?q=machine").get_json()["documents"]
    assert [d["title"] for d in found] == ["Machine Learning"]
    assert alice.get("/api/topics?q=%25").get_json()["total"] == 0  # '%' is searched literally

    res = alice.patch(f"/api/topics/{t['$id']}", json={"important": True, "status": "mastered"})
    assert res.get_json()["important"] is True and res.get_json()["status"] == "mastered"

    alice.put(f"/api/topics/{t['$id']}/notes", json={"notes": "<p>hello</p>"})
    assert alice.get(f"/api/topics/{t['$id']}/notes").get_json()["notes"] == "<p>hello</p>"

    assert alice.delete(f"/api/topics/{t['$id']}").status_code == 200
    assert alice.get(f"/api/topics/{t['$id']}").status_code == 404


def test_title_is_required(alice):
    assert alice.post("/api/topics", json={"title": "  "}).status_code == 400


def test_manual_review_status_sets_spaced_repetition(alice):
    t = make_topic(alice)
    res = alice.post(f"/api/topics/{t['$id']}/review", json={"status": "mastered"}).get_json()
    assert (res["ease_factor"], res["interval"], res["repetition_count"]) == (300, 30, 10)
    res = alice.post(f"/api/topics/{t['$id']}/review", json={}).get_json()
    assert res["repetition_count"] == 11


def test_due_notification_created_once_and_can_be_read(alice):
    past = (utc_now() - timedelta(days=1)).isoformat()
    make_topic(alice, nextReviewAt=past)
    first = alice.get("/api/notifications").get_json()["notifications"]
    second = alice.get("/api/notifications").get_json()["notifications"]
    assert len(first) == 1 and len(second) == 1 and "due" in first[0]["message"]
    nid = first[0]["$id"]
    assert alice.post(f"/api/notifications/{nid}/read").get_json()["isRead"] is True


# ------------------------------------------------------------ simple AI test (topic page)
def test_test_flow_hides_answers_until_submit_and_scores_server_side(app, alice):
    t = make_topic(alice, "Statistics")
    gen = alice.post(f"/api/topics/{t['$id']}/tests", json={}).get_json()
    assert len(gen["questions"]) == 5
    assert all("answer" not in q and "explanation" not in q for q in gen["questions"])

    sid = gen["sessionId"]
    wrong = {q["id"]: "not an option" for q in gen["questions"]}
    res = alice.post(f"/api/tests/{sid}/submit", json={"answers": wrong}).get_json()
    assert res["score"] == 0 and res["weaknesses"]
    assert set(res["correctAnswers"]) == set(wrong)
    assert alice.post(f"/api/tests/{sid}/submit", json={"answers": wrong}).status_code == 409

    topic = alice.get(f"/api/topics/{t['$id']}").get_json()
    assert topic["test_results"] == [0] and topic["weak_areas"] == res["weaknesses"]
    assert alice.get("/api/weaknesses").get_json()["weaknesses"][0]["count"] == 1


def test_weakness_test_points_can_be_claimed_only_once(app, alice):
    t = make_topic(alice)
    gen = alice.post(f"/api/topics/{t['$id']}/tests", json={"weakness": "Core idea"}).get_json()
    sid = gen["sessionId"]
    session = db.session.get(ReviewSession, sid)
    answers = {q["id"]: q["answer"] for q in session.questions}
    res = alice.post(f"/api/tests/{sid}/submit", json={"answers": answers}).get_json()
    assert res["score"] == 100 and res["pointsEarned"] == 50 and res["isWeaknessTest"] is True
    assert alice.post(f"/api/tests/{sid}/claim").get_json()["pointsClaimed"] == 50
    assert alice.post(f"/api/tests/{sid}/claim").status_code == 409
    assert alice.get("/api/progress").get_json()["total_points"] == 50


def test_other_user_cannot_submit_or_claim(alice, bob):
    t = make_topic(alice)
    sid = alice.post(f"/api/topics/{t['$id']}/tests", json={}).get_json()["sessionId"]
    assert bob.post(f"/api/tests/{sid}/submit", json={"answers": {}}).status_code == 404
    assert bob.post(f"/api/tests/{sid}/claim").status_code == 404


# ------------------------------------------------------------ documents + RAG tutor
TEXT = ("Photosynthesis is the process by which plants convert light energy into chemical energy. "
        "Chlorophyll in the leaves absorbs sunlight. " * 5).encode()


def upload(client, name="biology.txt", data=TEXT):
    return client.post("/api/documents/upload", data={"file": (io.BytesIO(data), name)},
                       content_type="multipart/form-data")


def test_upload_chat_with_citation_and_delete(alice):
    res = upload(alice)
    assert res.status_code == 201
    doc = res.get_json()["document"]
    assert doc["status"] == "ready" and doc["chunk_count"] >= 1

    chat = alice.post("/api/tutor/chat", json={"message": "How do plants do photosynthesis?",
                                              "document_ids": [doc["id"]]}).get_json()
    msg = chat["message"]
    assert msg["sufficient"] is True and msg["sources"][0]["filename"] == "biology.txt"
    assert msg["sources"][0]["page"] == 1

    conv_id = chat["conversation"]["id"]
    detail = alice.get(f"/api/tutor/conversations/{conv_id}").get_json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]

    assert alice.delete(f"/api/documents/{doc['id']}").status_code == 200
    assert alice.get(f"/api/documents/{doc['id']}").status_code == 404
    gone = alice.get(f"/api/tutor/conversations/{conv_id}").get_json()["messages"][1]
    assert gone["sources"] == []  # citations to the deleted document were removed

    assert alice.delete(f"/api/tutor/conversations/{conv_id}").status_code == 200
    assert alice.get(f"/api/tutor/conversations/{conv_id}").status_code == 404


def test_documents_are_private_between_users(alice, bob):
    doc = upload(alice).get_json()["document"]
    assert bob.get(f"/api/documents/{doc['id']}").status_code == 404
    assert bob.get(f"/api/documents/{doc['id']}/file").status_code == 404
    assert bob.delete(f"/api/documents/{doc['id']}").status_code == 404
    assert bob.get("/api/documents").get_json()["documents"] == []
    res = bob.post("/api/tutor/chat", json={"message": "photosynthesis?", "document_ids": [doc["id"]]})
    assert res.status_code == 404  # cannot retrieve from another user's document


def test_bad_uploads_are_rejected(alice):
    assert upload(alice, "virus.exe", b"MZ").status_code == 400
    res = upload(alice, "fake.pdf", b"this is not a pdf")
    assert res.status_code == 400 and "PDF" in res.get_json()["error"]
    assert upload(alice, "empty.txt", b"").status_code == 400
    assert alice.post("/api/documents/upload", data={}).status_code == 400
    assert alice.get("/api/documents").get_json()["documents"] == []  # nothing was stored


def test_chat_requires_a_selected_document(alice):
    res = alice.post("/api/tutor/chat", json={"message": "hello", "document_ids": []})
    assert res.status_code == 400


def test_summary_mode_and_file_download(alice):
    doc = upload(alice).get_json()["document"]
    res = alice.post("/api/tutor/chat", json={"message": "Summarize this document", "mode": "summarize",
                                              "document_ids": [doc["id"]]})
    assert res.status_code == 200
    file = alice.get(f"/api/documents/{doc['id']}/file")
    assert file.status_code == 200 and file.data == TEXT


# ------------------------------------------------------------ adaptive quiz
def correct_answer(question_id):
    return db.session.get(QuizQuestion, question_id).answer


def start_quiz(client, topic_id, **extra):
    quiz = client.post("/api/quizzes/generate", json={"topic_id": topic_id, "num_questions": 5, **extra}).get_json()["quiz"]
    start = client.post(f"/api/quizzes/{quiz['id']}/start").get_json()
    return quiz, start


def test_quiz_does_not_leak_answers_and_difficulty_goes_up(alice):
    t = make_topic(alice, "Algebra")
    quiz, start = start_quiz(alice, t["$id"], difficulty="medium")
    assert "answer" not in start["question"] and "explanation" not in start["question"]
    assert "questions" not in alice.get(f"/api/quizzes/{quiz['id']}").get_json()["quiz"]
    assert start["question"]["difficulty"] == "medium"

    aid, q = start["attempt_id"], start["question"]
    first = alice.post(f"/api/quiz-attempts/{aid}/answer",
                       json={"question_id": q["id"], "answer": correct_answer(q["id"])}).get_json()
    assert first["correct"] is True and first["difficulty_after"] == "medium"
    q2 = first["next_question"]
    second = alice.post(f"/api/quiz-attempts/{aid}/answer",
                        json={"question_id": q2["id"], "answer": correct_answer(q2["id"])}).get_json()
    assert second["difficulty_before"] == "medium" and second["difficulty_after"] == "hard"
    assert second["difficulty_changed"] is True
    assert second["next_question"]["difficulty"] == "hard"


def test_two_wrong_answers_make_the_quiz_easier(alice):
    t = make_topic(alice)
    _, start = start_quiz(alice, t["$id"], difficulty="medium")
    aid, q = start["attempt_id"], start["question"]
    r1 = alice.post(f"/api/quiz-attempts/{aid}/answer", json={"question_id": q["id"], "answer": "nope"}).get_json()
    r2 = alice.post(f"/api/quiz-attempts/{aid}/answer",
                    json={"question_id": r1["next_question"]["id"], "answer": "nope"}).get_json()
    assert r2["difficulty_after"] == "easy" and r2["next_question"]["difficulty"] == "easy"


def test_duplicate_and_out_of_order_answers_are_blocked(alice):
    t = make_topic(alice)
    _, start = start_quiz(alice, t["$id"])
    aid, q = start["attempt_id"], start["question"]
    body = {"question_id": q["id"], "answer": correct_answer(q["id"])}
    assert alice.post(f"/api/quiz-attempts/{aid}/answer", json=body).status_code == 200
    assert alice.post(f"/api/quiz-attempts/{aid}/answer", json=body).status_code == 409


def test_end_feedback_mode_hides_correctness_until_results(alice):
    t = make_topic(alice)
    _, start = start_quiz(alice, t["$id"], feedback_mode="end")
    q = start["question"]
    res = alice.post(f"/api/quiz-attempts/{start['attempt_id']}/answer",
                     json={"question_id": q["id"], "answer": correct_answer(q["id"])}).get_json()
    assert "correct" not in res and "correct_answer" not in res and res["recorded"] is True


def play_all(client, start, answer_correctly=True):
    aid, q = start["attempt_id"], start["question"]
    while q:
        ans = correct_answer(q["id"]) if answer_correctly else "wrong"
        res = client.post(f"/api/quiz-attempts/{aid}/answer", json={"question_id": q["id"], "answer": ans}).get_json()
        q = res["next_question"]
    return aid


def test_finished_quiz_updates_mastery_gaps_and_recommendations(alice):
    strong = make_topic(alice, "Strong topic")
    weak = make_topic(alice, "Weak topic")
    assert alice.get("/api/mastery").get_json()["summary"]["not_assessed"] == 2  # nothing assessed yet

    _, s1 = start_quiz(alice, strong["$id"])
    aid_strong = play_all(alice, s1, True)
    _, s2 = start_quiz(alice, weak["$id"])
    aid_weak = play_all(alice, s2, False)

    results = alice.get(f"/api/quiz-attempts/{aid_weak}/results").get_json()
    assert results["status"] == "completed" and results["score"] == 0 and len(results["missed"]) == 5
    assert results["mastery"]["status"] == "needs_revision"
    assert any(step["type"] == "retry_weak" for step in results["next_steps"])
    assert alice.get(f"/api/quiz-attempts/{aid_strong}/results").get_json()["score"] == 100.0

    mastery = {m["title"]: m for m in alice.get("/api/mastery").get_json()["topics"]}
    assert mastery["Strong topic"]["status"] == "strong" and mastery["Weak topic"]["status"] == "needs_revision"

    gaps = alice.get("/api/knowledge-gaps").get_json()["gaps"]
    assert any(g["title"] == "Weak topic" and g["type"] == "low_mastery" and g["reason"] for g in gaps)

    recs = alice.get("/api/recommendations").get_json()["recommendations"]
    assert recs[0]["title"] == "Weak topic" and "below the 60% target" in recs[0]["reason"]
    assert recs[0]["id"] and recs[0]["action"]["url"].startswith("/quiz?topic=")

    # feedback is stored and changes the next result
    assert alice.post(f"/api/recommendations/{recs[0]['id']}/feedback", json={"action": "not_relevant"}).status_code == 200
    again = alice.get("/api/recommendations").get_json()["recommendations"]
    assert all(r["title"] != "Weak topic" for r in again)
    assert alice.post(f"/api/recommendations/{recs[0]['id']}/feedback", json={"action": "bogus"}).status_code == 400


def test_quiz_from_document_has_source_references(alice):
    doc = upload(alice).get_json()["document"]
    quiz = alice.post("/api/quizzes/generate", json={"document_id": doc["id"], "num_questions": 3}).get_json()["quiz"]
    start = alice.post(f"/api/quizzes/{quiz['id']}/start").get_json()
    q = start["question"]
    res = alice.post(f"/api/quiz-attempts/{start['attempt_id']}/answer",
                     json={"question_id": q["id"], "answer": "wrong"}).get_json()
    assert res["source"]["filename"] == "biology.txt" and res["source"]["page"] == 1


def test_quiz_needs_a_topic_or_document_and_respects_ownership(alice, bob):
    assert alice.post("/api/quizzes/generate", json={}).status_code == 400
    t = make_topic(alice)
    quiz, start = start_quiz(alice, t["$id"])
    assert bob.post(f"/api/quizzes/{quiz['id']}/start").status_code == 404
    assert bob.post(f"/api/quiz-attempts/{start['attempt_id']}/answer", json={}).status_code == 404
    assert bob.post("/api/quizzes/generate", json={"topic_id": t["$id"]}).status_code == 404


# ------------------------------------------------------------ prerequisites + gaps
def test_prerequisite_gap_and_cycle_protection(app, alice):
    stats = make_topic(alice, "Statistics")
    ml = make_topic(alice, "Machine Learning")
    uid = alice.get("/api/auth/me").get_json()["user"]["$id"]
    assert alice.post(f"/api/topics/{ml['$id']}/prerequisites", json={"prerequisite_id": stats["$id"]}).status_code == 201
    # ML needs Statistics, so Statistics cannot also need ML
    assert alice.post(f"/api/topics/{stats['$id']}/prerequisites", json={"prerequisite_id": ml["$id"]}).status_code == 400

    db.session.add(MasteryEvent(user_id=uid, topic_id=stats["$id"], source="quiz", score=0.3, n_items=5))
    db.session.add(MasteryEvent(user_id=uid, topic_id=ml["$id"], source="quiz", score=0.9, n_items=5))
    db.session.commit()
    gaps = alice.get("/api/knowledge-gaps").get_json()["gaps"]
    pg = [g for g in gaps if g["type"] == "prerequisite_gap"]
    assert pg and pg[0]["title"] == "Statistics" and "Machine Learning" in pg[0]["reason"]
    assert pg[0]["affects_titles"] == ["Machine Learning"]
