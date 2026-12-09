"""Feature C: AI tutor that answers from the learner's own uploaded material (RAG)."""
from flask import Blueprint, g, jsonify

from ..extensions import db
from ..models.base import utc_now
from ..models.document import Conversation, Document, DocumentChunk, Message
from ..models.learning import LearningActivity
from ..services.llm_service import get_llm
from ..services.retrieval_service import rank_chunks, spread_sample
from ..services.tutor_service import SYSTEM_PROMPT, VALID_MODES, build_messages, parse_answer
from ..utils.permissions import login_required, owned_or_404
from ..utils.rate_limit import rate_limit
from ..utils.validators import json_body

bp = Blueprint("tutor", __name__, url_prefix="/api/tutor")

BROAD_MODES = {"summarize", "outline", "flashcards"}
TOP_K = 6
BROAD_CHUNKS = 12


def _selected_documents(ids):
    if not isinstance(ids, list) or not 1 <= len(ids) <= 10:
        return None, "Please select 1 to 10 documents."
    docs = []
    for doc_id in ids:
        doc = owned_or_404(Document, str(doc_id))  # ownership is checked for EVERY document
        if doc.status != "ready":
            return None, f"'{doc.filename}' is not ready yet."
        docs.append(doc)
    return docs, None


def _gather_chunks(user_id, docs, question, mode):
    """Pick the passages to show the AI. Always limited to this user's selected documents."""
    ids = [d.id for d in docs]
    chunks = (DocumentChunk.query.filter(DocumentChunk.user_id == user_id, DocumentChunk.document_id.in_(ids))
              .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index).all())
    if not chunks:
        return []
    if mode in BROAD_MODES:
        return spread_sample(chunks, BROAD_CHUNKS)
    qvec = get_llm().embed([question], "RETRIEVAL_QUERY")[0]
    ranked = rank_chunks(qvec, [c.embedding for c in chunks], TOP_K)
    return [chunks[i] for i, _ in ranked]


@bp.post("/chat")
@login_required
@rate_limit("ai_chat", 30, 600)
def chat():
    data = json_body()
    question = str(data.get("message", "")).strip()
    if not question or len(question) > 2000:
        return jsonify(error="Please type a message (up to 2000 characters)."), 400
    mode = str(data.get("mode") or "ask")
    if mode not in VALID_MODES:
        mode = "ask"
    docs, error = _selected_documents(data.get("document_ids"))
    if error:
        return jsonify(error=error), 400

    uid = g.current_user.id
    conv_id = data.get("conversation_id")
    conv = owned_or_404(Conversation, str(conv_id)) if conv_id else None
    if conv is None:
        conv = Conversation(user_id=uid, title=question[:60])
        db.session.add(conv)
        db.session.flush()

    history = [{"role": m.role, "content": m.content} for m in
               Message.query.filter_by(conversation_id=conv.id).order_by(Message.created_at.desc()).limit(6).all()][::-1]

    chunks = _gather_chunks(uid, docs, question, mode)
    names = {d.id: d.filename for d in docs}
    sources = [{"n": i, "doc_name": names[c.document_id], "page": c.page_number, "text": c.text,
                "document_id": c.document_id} for i, c in enumerate(chunks, 1)]

    text = get_llm().generate(
        build_messages(mode, question, sources, history, allow_general=bool(data.get("allow_general"))),
        system=SYSTEM_PROMPT, json_mode=True, temperature=0.3, purpose="tutor",
        hints={"sources": [s["text"] for s in sources]},
    )
    answer, used, sufficient = parse_answer(text, len(sources))
    if not sources:
        answer, used, sufficient = "The selected documents do not contain any readable text.", [], False

    citations = [{"n": s["n"], "document_id": s["document_id"], "filename": s["doc_name"], "page": s["page"],
                  "snippet": s["text"][:220]} for s in sources if s["n"] in used]

    db.session.add(Message(conversation_id=conv.id, user_id=uid, role="user", content=question))
    reply = Message(conversation_id=conv.id, user_id=uid, role="assistant", content=answer,
                    sources=citations, sufficient=sufficient)
    db.session.add(reply)
    conv.updated_at = utc_now()
    # a tutor chat is activity, NOT proof of mastery
    db.session.add(LearningActivity(user_id=uid, activity_type="tutor_chat"))
    db.session.commit()
    return jsonify(conversation=conv.to_dict(), message=reply.to_dict())


@bp.get("/conversations")
@login_required
def list_conversations():
    rows = Conversation.query.filter_by(user_id=g.current_user.id).order_by(Conversation.updated_at.desc()).limit(50).all()
    return jsonify(conversations=[c.to_dict() for c in rows])


@bp.get("/conversations/<conv_id>")
@login_required
def get_conversation(conv_id):
    conv = owned_or_404(Conversation, conv_id)
    msgs = Message.query.filter_by(conversation_id=conv.id).order_by(Message.created_at.asc()).all()
    return jsonify(conversation=conv.to_dict(), messages=[m.to_dict() for m in msgs])


@bp.delete("/conversations/<conv_id>")
@login_required
def delete_conversation(conv_id):
    conv = owned_or_404(Conversation, conv_id)
    Message.query.filter_by(conversation_id=conv.id).delete(synchronize_session=False)
    db.session.delete(conv)
    db.session.commit()
    return jsonify(ok=True)
