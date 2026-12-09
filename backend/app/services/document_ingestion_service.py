"""Upload pipeline: validate -> extract text per page -> chunk -> embed -> save.

It runs inside the upload request (no background worker needed for a small app).
The original file is stored in PostgreSQL, so it survives Render redeploys.
"""
import io
import logging
import os

from ..extensions import db
from ..models.document import Document, DocumentChunk, DocumentFile
from .chunking import chunk_pages
from .llm_service import LLMError, get_llm

log = logging.getLogger(__name__)

MAX_PAGES = 150
ALLOWED_EXTENSIONS = {".pdf", ".txt"}
TXT_PAGE_CHARS = 3500


class IngestError(Exception):
    """A problem with the uploaded file; the message is safe to show to the user."""


def safe_filename(name: str) -> str:
    base = os.path.basename(name or "document").strip().replace("\x00", "")
    return (base or "document")[:200]


def validate_upload(filename: str, data: bytes):
    """Cheap checks done BEFORE anything is stored."""
    ext = os.path.splitext(filename.lower())[1]
    if ext not in ALLOWED_EXTENSIONS:
        raise IngestError("Only PDF and TXT files are supported.")
    if not data:
        raise IngestError("The file is empty.")
    if ext == ".pdf" and not data.lstrip()[:5].startswith(b"%PDF"):
        raise IngestError("This file does not look like a valid PDF.")


def extract_pages(filename: str, data: bytes):
    """Return [(page_number, text), ...] or raise IngestError."""
    ext = os.path.splitext(filename.lower())[1]
    if ext not in ALLOWED_EXTENSIONS:
        raise IngestError("Only PDF and TXT files are supported.")
    if not data:
        raise IngestError("The file is empty.")

    if ext == ".txt":
        text = data.decode("utf-8", errors="replace")
        pages = [(i // TXT_PAGE_CHARS + 1, text[i:i + TXT_PAGE_CHARS]) for i in range(0, len(text), TXT_PAGE_CHARS)]
    else:
        if not data.lstrip()[:5].startswith(b"%PDF"):
            raise IngestError("This file does not look like a valid PDF.")
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                if not reader.decrypt(""):
                    raise IngestError("Password-protected PDFs are not supported.")
            if len(reader.pages) > MAX_PAGES:
                raise IngestError(f"This PDF has {len(reader.pages)} pages. The limit is {MAX_PAGES}.")
            pages = [(i, page.extract_text() or "") for i, page in enumerate(reader.pages, 1)]
        except IngestError:
            raise
        except Exception:
            raise IngestError("Could not read this PDF. It may be damaged.")

    if not any(text.strip() for _, text in pages):
        raise IngestError("No readable text was found. Scanned (image-only) PDFs are not supported yet.")
    return pages


def _process(doc: Document, data: bytes):
    """Fill in chunks + embeddings for a Document row. Always leaves the row 'ready' or 'failed'."""
    try:
        pages = extract_pages(doc.filename, data)
        chunks = chunk_pages(pages)
        if not chunks:
            raise IngestError("No readable text was found in this file.")
        vectors = get_llm().embed([c["text"] for c in chunks], "RETRIEVAL_DOCUMENT")
        DocumentChunk.query.filter_by(document_id=doc.id).delete(synchronize_session=False)
        db.session.add_all([
            DocumentChunk(document_id=doc.id, user_id=doc.user_id, chunk_index=c["chunk_index"],
                          page_number=c["page"], text=c["text"], embedding=v)
            for c, v in zip(chunks, vectors)
        ])
        doc.page_count = len(pages)
        doc.chunk_count = len(chunks)
        doc.status, doc.error_message = "ready", None
    except (IngestError, LLMError) as e:
        db.session.rollback()
        doc = db.session.get(Document, doc.id)
        doc.status, doc.error_message = "failed", (getattr(e, "message", None) or str(e))[:300]
    except Exception:
        db.session.rollback()
        log.exception("Unexpected error while processing a document")  # no document text is logged
        doc = db.session.get(Document, doc.id)
        doc.status, doc.error_message = "failed", "Something went wrong while processing this file."
    db.session.commit()
    return doc


def ingest(user_id: str, filename: str, data: bytes) -> Document:
    filename = safe_filename(filename)
    validate_upload(filename, data)
    ext = os.path.splitext(filename.lower())[1]
    doc = Document(user_id=user_id, filename=filename, size_bytes=len(data), status="processing",
                   content_type="application/pdf" if ext == ".pdf" else "text/plain")
    db.session.add(doc)
    db.session.flush()  # gives the document its id
    db.session.add(DocumentFile(document_id=doc.id, data=data))
    db.session.commit()
    return _process(doc, data)


def reprocess(doc: Document) -> Document:
    """Try again for a failed document (the original file is still stored)."""
    stored = db.session.get(DocumentFile, doc.id)
    if stored is None:
        raise IngestError("The original file is missing. Please upload it again.")
    doc.status, doc.error_message = "processing", None
    db.session.commit()
    return _process(doc, stored.data)
