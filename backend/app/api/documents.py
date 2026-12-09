from flask import Blueprint, Response, g, jsonify, request

from ..extensions import db
from ..models.document import Document, DocumentChunk, DocumentFile, Message
from ..services.document_ingestion_service import IngestError, ingest, reprocess
from ..utils.permissions import login_required, owned_or_404
from ..utils.rate_limit import rate_limit

bp = Blueprint("documents", __name__, url_prefix="/api/documents")
MAX_DOCUMENTS_PER_USER = 15


@bp.post("/upload")
@login_required
@rate_limit("upload", 10, 600)
def upload():
    file = request.files.get("file")
    if file is None or not file.filename:
        return jsonify(error="Please choose a PDF or TXT file."), 400
    if Document.query.filter_by(user_id=g.current_user.id).count() >= MAX_DOCUMENTS_PER_USER:
        return jsonify(error=f"You can keep up to {MAX_DOCUMENTS_PER_USER} documents. Delete one first."), 400
    data = file.read()
    try:
        doc = ingest(g.current_user.id, file.filename, data)
    except IngestError as e:
        return jsonify(error=str(e)), 400
    return jsonify(document=doc.to_dict()), 201


@bp.get("")
@login_required
def list_documents():
    docs = Document.query.filter_by(user_id=g.current_user.id).order_by(Document.created_at.desc()).all()
    return jsonify(documents=[d.to_dict() for d in docs])


@bp.get("/<doc_id>")
@login_required
def get_document(doc_id):
    return jsonify(document=owned_or_404(Document, doc_id).to_dict())


@bp.post("/<doc_id>/process")
@login_required
@rate_limit("upload", 10, 600)
def process_again(doc_id):
    doc = owned_or_404(Document, doc_id)
    if doc.status == "processing":
        return jsonify(error="This document is already being processed."), 409
    try:
        doc = reprocess(doc)
    except IngestError as e:
        return jsonify(error=str(e)), 400
    return jsonify(document=doc.to_dict())


@bp.get("/<doc_id>/file")
@login_required
def download(doc_id):
    doc = owned_or_404(Document, doc_id)
    stored = db.session.get(DocumentFile, doc.id)
    if stored is None:
        return jsonify(error="File not found."), 404
    return Response(stored.data, mimetype=doc.content_type, headers={
        "Content-Disposition": f'inline; filename="{doc.id}{".pdf" if doc.content_type == "application/pdf" else ".txt"}"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=300",
    })


@bp.delete("/<doc_id>")
@login_required
def delete_document(doc_id):
    doc = owned_or_404(Document, doc_id)
    uid = g.current_user.id
    from ..models.quiz import Quiz
    DocumentChunk.query.filter_by(document_id=doc.id).delete(synchronize_session=False)
    DocumentFile.query.filter_by(document_id=doc.id).delete(synchronize_session=False)
    Quiz.query.filter_by(user_id=uid, document_id=doc.id).update({"document_id": None}, synchronize_session=False)
    # remove citations that point to this document from saved chat messages
    for m in Message.query.filter_by(user_id=uid, role="assistant").all():
        if any(s.get("document_id") == doc.id for s in (m.sources or [])):
            m.sources = [s for s in m.sources if s.get("document_id") != doc.id]
    db.session.delete(doc)
    db.session.commit()
    return jsonify(ok=True)
