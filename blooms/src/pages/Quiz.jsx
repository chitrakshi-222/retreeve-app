import React, { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import aiService from "../api/ai_service";
import topicService from "../appwrite/topic_service";

const LEVEL_STYLE = {
  easy: "bg-green-100 text-green-800",
  medium: "bg-yellow-100 text-yellow-800",
  hard: "bg-red-100 text-red-800",
};
const LEVELS = ["easy", "medium", "hard"];

export default function Quiz() {
  const [params] = useSearchParams();
  const navigate = useNavigate();

  const [phase, setPhase] = useState("setup"); // setup | loading | active | results
  const [error, setError] = useState("");

  // setup form
  const [topics, setTopics] = useState([]);
  const [docs, setDocs] = useState([]);
  const [topicId, setTopicId] = useState(params.get("topic") || "");
  const [documentId, setDocumentId] = useState("");
  const [numQuestions, setNumQuestions] = useState(5);
  const [difficulty, setDifficulty] = useState("medium");
  const [feedbackMode, setFeedbackMode] = useState("immediate");
  const [objective, setObjective] = useState("");

  // active quiz
  const [attemptId, setAttemptId] = useState(null);
  const [question, setQuestion] = useState(null);
  const [level, setLevel] = useState("medium");
  const [chosen, setChosen] = useState("");
  const [feedback, setFeedback] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const shownAt = useRef(Date.now());
  const [results, setResults] = useState(null);

  useEffect(() => {
    (async () => {
      const t = await topicService.getUserTopics();
      setTopics(t.documents || []);
      try {
        const d = await aiService.listDocuments();
        setDocs(d.documents.filter((x) => x.status === "ready"));
      } catch {
        /* documents are optional */
      }
    })();
  }, []);

  const begin = async (payload) => {
    setError("");
    setPhase("loading");
    try {
      const { quiz } = await aiService.generateQuiz(payload);
      const start = await aiService.startQuiz(quiz.id);
      setAttemptId(start.attempt_id);
      setQuestion(start.question);
      setLevel(start.difficulty);
      setFeedbackMode(start.feedback_mode);
      setChosen("");
      setFeedback(null);
      shownAt.current = Date.now();
      setPhase("active");
    } catch (e) {
      setError(e.message);
      setPhase("setup");
    }
  };

  const onGenerate = () => {
    if (!topicId && !documentId) return setError("Please choose a topic or a document.");
    begin({
      topic_id: topicId || null,
      document_id: documentId || null,
      num_questions: numQuestions,
      difficulty,
      feedback_mode: feedbackMode,
      objective: objective.trim() || null,
    });
  };

  const showResults = async (id) => {
    const res = await aiService.completeAttempt(id);
    setResults(res);
    setPhase("results");
  };

  const submit = async () => {
    if (!chosen || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      const res = await aiService.answerQuestion(attemptId, {
        question_id: question.id,
        answer: chosen,
        response_time_ms: Date.now() - shownAt.current,
      });
      setFeedback(res);
    } catch (e) {
      setError(e.message);
    } finally {
      setSubmitting(false);
    }
  };

  const next = async () => {
    if (feedback.finished) return showResults(attemptId);
    setQuestion(feedback.next_question);
    setLevel(feedback.next_question.difficulty);
    setChosen("");
    setFeedback(null);
    shownAt.current = Date.now();
  };

  const retryStep = (step) => {
    setResults(null);
    begin({
      topic_id: step.topic_id,
      document_id: step.document_id,
      num_questions: 5,
      difficulty: step.difficulty,
      feedback_mode: "immediate",
      objective: step.objective || null,
    });
  };

  const reset = () => {
    setResults(null);
    setPhase("setup");
  };

  // ---------------------------------------------------------------- views
  if (phase === "loading") {
    return <div className="p-6 min-h-screen bg-gray-50">Writing your quiz with AI... this can take up to a minute.</div>;
  }

  if (phase === "active" && question) {
    const answeredCount = feedback ? feedback.answered : question.number - 1;
    return (
      <div className="p-6 min-h-screen bg-gray-50">
        <div className="max-w-2xl mx-auto bg-white rounded-xl shadow-md p-6">
          <div className="flex justify-between items-center mb-4">
            <p className="text-sm text-gray-600">Question {question.number} of {question.total}</p>
            <span className={`text-xs px-2 py-1 rounded-full ${LEVEL_STYLE[level]}`}>Difficulty: {level}</span>
          </div>
          <div className="w-full bg-gray-100 rounded-full h-2 mb-4">
            <div className="bg-[#3b5d42] h-2 rounded-full" style={{ width: `${(answeredCount / question.total) * 100}%` }} />
          </div>
          <h2 className="text-lg font-semibold mb-4">{question.question}</h2>
          <div className="space-y-2">
            {question.choices.map((choice) => {
              let style = "border";
              if (feedback && feedbackMode === "immediate") {
                if (choice === feedback.correct_answer) style = "border-2 border-green-500 bg-green-50";
                else if (choice === chosen) style = "border-2 border-red-400 bg-red-50";
              } else if (choice === chosen) style = "border-2 border-[#3b5d42] bg-gray-50";
              return (
                <label key={choice} className={`flex items-center gap-2 p-3 rounded-lg cursor-pointer ${style}`}>
                  <input type="radio" name="choice" checked={chosen === choice} disabled={!!feedback}
                    onChange={() => setChosen(choice)} />
                  <span>{choice}</span>
                </label>
              );
            })}
          </div>

          {error && <p className="text-red-600 text-sm mt-3">{error}</p>}

          {feedback && feedbackMode === "immediate" && (
            <div className={`mt-4 p-3 rounded-lg ${feedback.correct ? "bg-green-50" : "bg-red-50"}`}>
              <p className="font-semibold">{feedback.correct ? "Correct!" : "Not quite."}</p>
              <p className="text-sm text-gray-700 mt-1">{feedback.explanation}</p>
              {feedback.source && (
                <p className="text-xs text-gray-500 mt-1">
                  Source: {feedback.source.filename}{feedback.source.page ? `, page ${feedback.source.page}` : ""}
                </p>
              )}
              {feedback.difficulty_changed && (
                <p className="text-xs mt-2 font-medium text-blue-700">
                  Difficulty {LEVELS.indexOf(feedback.difficulty_after) > LEVELS.indexOf(feedback.difficulty_before)
                    ? "increased" : "decreased"} to {feedback.difficulty_after} based on your recent answers.
                </p>
              )}
            </div>
          )}
          {feedback && feedbackMode === "end" && (
            <p className="mt-4 text-sm text-gray-600">Answer saved. You will see the results at the end.</p>
          )}

          <div className="mt-5 flex justify-end">
            {!feedback ? (
              <button onClick={submit} disabled={!chosen || submitting}
                className="px-5 py-2 rounded-lg bg-[#3b5d42] text-white disabled:opacity-50">
                {submitting ? "Checking..." : "Submit answer"}
              </button>
            ) : (
              <button onClick={next} className="px-5 py-2 rounded-lg bg-yellow-400 font-semibold hover:bg-yellow-500">
                {feedback.finished ? "See results" : "Next question"}
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  if (phase === "results" && results) {
    return (
      <div className="p-6 min-h-screen bg-gray-50">
        <div className="max-w-3xl mx-auto space-y-6">
          <div className="bg-white rounded-xl shadow-md p-6 text-center">
            <h1 className="text-xl font-bold">{results.title}</h1>
            <p className={`text-5xl font-bold mt-3 ${results.score >= 50 ? "text-green-600" : "text-red-600"}`}>
              {results.score}%
            </p>
            <p className="text-gray-600">{results.correct} of {results.total} correct</p>
            {results.mastery && (
              <p className="text-sm mt-3">
                Mastery of <strong>{results.mastery.title}</strong>:{" "}
                {results.mastery.before === null ? "first assessment" : `${Math.round(results.mastery.before * 100)}%`}
                {" → "}<strong>{Math.round(results.mastery.after * 100)}%</strong>
                {" "}({results.mastery.status.replace("_", " ")})
              </p>
            )}
            {!results.mastery && (
              <p className="text-xs text-gray-500 mt-3">
                This quiz was not linked to a topic, so it does not change your mastery. Choose a topic next time to track it.
              </p>
            )}
          </div>

          <div className="bg-white rounded-xl shadow-md p-5">
            <h2 className="font-semibold mb-2">By difficulty</h2>
            <div className="flex gap-3 flex-wrap">
              {LEVELS.map((lvl) => (
                <span key={lvl} className={`px-3 py-1 rounded-full text-sm ${LEVEL_STYLE[lvl]}`}>
                  {lvl}: {results.by_difficulty[lvl].correct}/{results.by_difficulty[lvl].total}
                </span>
              ))}
            </div>
            <h2 className="font-semibold mt-4 mb-2">By concept</h2>
            <ul className="text-sm space-y-1">
              {results.by_concept.map((c) => (
                <li key={c.concept}>
                  {c.concept}: {c.correct}/{c.total}{" "}
                  <span className={c.status === "mastered" ? "text-green-700" : "text-red-700"}>
                    ({c.status === "mastered" ? "mastered" : "needs revision"})
                  </span>
                </li>
              ))}
              {results.not_assessed_concepts.length > 0 && (
                <li className="text-gray-500">Not assessed: {results.not_assessed_concepts.join(", ")}</li>
              )}
            </ul>
          </div>

          {results.missed.length > 0 && (
            <div className="bg-white rounded-xl shadow-md p-5">
              <h2 className="font-semibold mb-2">Questions you missed</h2>
              <div className="space-y-4">
                {results.missed.map((m, i) => (
                  <div key={i} className="text-sm border-b pb-3">
                    <p className="font-medium">{m.question}</p>
                    <p className="text-red-700">Your answer: {m.your_answer}</p>
                    <p className="text-green-700">Correct answer: {m.correct_answer}</p>
                    <p className="text-gray-700 mt-1">{m.explanation}</p>
                    {m.source && (
                      <p className="text-xs text-gray-500">Source: {m.source.filename}, page {m.source.page}</p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="bg-white rounded-xl shadow-md p-5">
            <h2 className="font-semibold mb-2">Next steps</h2>
            <div className="flex flex-wrap gap-3">
              {results.next_steps.map((s, i) =>
                s.type === "review" ? (
                  <button key={i} onClick={() => navigate(s.url)}
                    className="px-4 py-2 rounded-lg bg-gray-100 hover:bg-gray-200 text-sm">{s.label}</button>
                ) : (
                  <button key={i} onClick={() => retryStep(s)}
                    className="px-4 py-2 rounded-lg bg-[#3b5d42] text-white text-sm hover:opacity-90">{s.label}</button>
                )
              )}
              <button onClick={() => navigate("/insights")}
                className="px-4 py-2 rounded-lg bg-gray-100 hover:bg-gray-200 text-sm">See my insights</button>
              <button onClick={reset} className="px-4 py-2 rounded-lg bg-gray-100 hover:bg-gray-200 text-sm">New quiz</button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // setup
  return (
    <div className="p-6 min-h-screen bg-gray-50">
      <div className="max-w-xl mx-auto bg-white rounded-xl shadow-md p-6 space-y-4">
        <h1 className="text-2xl font-bold">Adaptive Quiz</h1>
        <p className="text-sm text-gray-600">
          The AI writes questions and the difficulty adapts to how you answer.
        </p>
        {error && <p className="text-red-600 text-sm">{error}</p>}

        <label className="block text-sm font-medium">Topic (tracks your mastery)
          <select value={topicId} onChange={(e) => setTopicId(e.target.value)} className="border p-2 rounded w-full mt-1">
            <option value="">None</option>
            {topics.map((t) => (<option key={t.$id} value={t.$id}>{t.title}</option>))}
          </select>
        </label>
        <label className="block text-sm font-medium">Document (optional, questions will use it)
          <select value={documentId} onChange={(e) => setDocumentId(e.target.value)} className="border p-2 rounded w-full mt-1">
            <option value="">None</option>
            {docs.map((d) => (<option key={d.id} value={d.id}>{d.filename}</option>))}
          </select>
        </label>
        <label className="block text-sm font-medium">Focus / learning objective (optional)
          <input value={objective} onChange={(e) => setObjective(e.target.value)} maxLength={300}
            placeholder="e.g. gradient descent" className="border p-2 rounded w-full mt-1" />
        </label>
        <div className="grid grid-cols-3 gap-3">
          <label className="block text-sm font-medium">Questions
            <select value={numQuestions} onChange={(e) => setNumQuestions(Number(e.target.value))} className="border p-2 rounded w-full mt-1">
              {[3, 5, 7, 10].map((n) => (<option key={n} value={n}>{n}</option>))}
            </select>
          </label>
          <label className="block text-sm font-medium">Start at
            <select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} className="border p-2 rounded w-full mt-1">
              {LEVELS.map((l) => (<option key={l} value={l}>{l}</option>))}
            </select>
          </label>
          <label className="block text-sm font-medium">Feedback
            <select value={feedbackMode} onChange={(e) => setFeedbackMode(e.target.value)} className="border p-2 rounded w-full mt-1">
              <option value="immediate">After each</option>
              <option value="end">At the end</option>
            </select>
          </label>
        </div>
        <button onClick={onGenerate}
          className="w-full py-2 rounded-lg bg-yellow-400 font-semibold hover:bg-yellow-500">
          Start quiz
        </button>
      </div>
    </div>
  );
}
