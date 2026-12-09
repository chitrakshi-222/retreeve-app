from ..extensions import db
from .base import iso, new_id, utc_now

DT = db.DateTime(timezone=True)


def _fk(table, nullable=False, ondelete="CASCADE"):
    return db.Column(db.String(32), db.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=True)


class Document(db.Model):
    __tablename__ = "documents"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    filename = db.Column(db.String(255), nullable=False)
    content_type = db.Column(db.String(100), nullable=False, default="application/pdf")
    size_bytes = db.Column(db.Integer, nullable=False, default=0)
    page_count = db.Column(db.Integer, nullable=False, default=0)
    chunk_count = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(20), nullable=False, default="processing")  # processing | ready | failed
    error_message = db.Column(db.String(300))
    created_at = db.Column(DT, nullable=False, default=utc_now)

    def to_dict(self):
        return {
            "id": self.id,
            "filename": self.filename,
            "size_bytes": self.size_bytes,
            "page_count": self.page_count,
            "chunk_count": self.chunk_count,
            "status": self.status,
            "error_message": self.error_message,
            "created_at": iso(self.created_at),
        }


class DocumentFile(db.Model):
    """The original file, kept in PostgreSQL so it survives redeploys (Render's disk is temporary)."""

    __tablename__ = "document_files"

    document_id = db.Column(db.String(32), db.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    data = db.Column(db.LargeBinary, nullable=False)


class DocumentChunk(db.Model):
    __tablename__ = "document_chunks"
    __table_args__ = (db.Index("ix_chunks_user_doc", "user_id", "document_id"),)

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    document_id = _fk("documents")
    user_id = _fk("users")
    chunk_index = db.Column(db.Integer, nullable=False)
    page_number = db.Column(db.Integer)
    text = db.Column(db.Text, nullable=False)
    embedding = db.Column(db.JSON, nullable=False)  # list of floats (normalised)


class Conversation(db.Model):
    __tablename__ = "conversations"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    user_id = _fk("users")
    title = db.Column(db.String(120), nullable=False, default="New chat")
    created_at = db.Column(DT, nullable=False, default=utc_now)
    updated_at = db.Column(DT, nullable=False, default=utc_now, onupdate=utc_now)

    def to_dict(self):
        return {"id": self.id, "title": self.title, "created_at": iso(self.created_at), "updated_at": iso(self.updated_at)}


class Message(db.Model):
    __tablename__ = "messages"

    id = db.Column(db.String(32), primary_key=True, default=new_id)
    conversation_id = _fk("conversations")
    user_id = _fk("users")
    role = db.Column(db.String(12), nullable=False)  # user | assistant
    content = db.Column(db.Text, nullable=False)
    sources = db.Column(db.JSON, nullable=False, default=list)
    sufficient = db.Column(db.Boolean)
    created_at = db.Column(DT, nullable=False, default=utc_now)

    def to_dict(self):
        return {
            "id": self.id,
            "role": self.role,
            "content": self.content,
            "sources": list(self.sources or []),
            "sufficient": self.sufficient,
            "created_at": iso(self.created_at),
        }
