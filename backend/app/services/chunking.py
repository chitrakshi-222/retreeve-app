"""Split document text into overlapping chunks (pure functions)."""
import re

MAX_CHUNKS = 400
MIN_CHUNK_CHARS = 20


def clean_text(text: str) -> str:
    """Light cleaning that keeps line breaks (so code and lists survive)."""
    text = (text or "").replace("\x00", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_into_chunks(text: str, size: int = 1000, overlap: int = 150):
    """Cut text into pieces of about `size` characters.

    We try to cut at a paragraph, a line, a sentence or a space, in that order,
    so that chunks do not end in the middle of a word. Consecutive chunks share
    `overlap` characters so an idea on the border is not lost.
    """
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]

    chunks = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window_start = start + int(size * 0.6)
            cut = -1
            for sep, extra in (("\n\n", 0), ("\n", 0), (". ", 1), (" ", 0)):
                pos = text.rfind(sep, window_start, end)
                if pos != -1:
                    cut = pos + extra
                    break
            if cut > start:
                end = cut
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def chunk_pages(pages, size: int = 1000, overlap: int = 150, max_chunks: int = MAX_CHUNKS):
    """pages: list of (page_number, text). Returns list of dicts with page numbers."""
    result = []
    for page_number, raw in pages:
        for piece in split_into_chunks(clean_text(raw), size, overlap):
            if len(piece) < MIN_CHUNK_CHARS:
                continue
            result.append({"page": page_number, "text": piece, "chunk_index": len(result)})
            if len(result) >= max_chunks:
                return result
    return result
