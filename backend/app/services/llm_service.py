"""One place that talks to the AI provider (Gemini by default).

Business code calls `get_llm().generate(...)` / `.embed(...)` and never knows which provider is used.
To add another provider later, write a class with the same two methods and register it in `get_llm`.

Secrets come from environment variables only. We never log prompts, document text or API keys.
"""
import json
import logging
import math
import re
import time
import zlib

import requests
from flask import current_app

log = logging.getLogger(__name__)


class LLMError(Exception):
    """An AI problem with a message that is safe to show to the user."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.message = message
        self.status = status


# ---------------------------------------------------------------- helpers

def parse_json_loose(text: str):
    """Parse JSON from a model answer, even if it is wrapped in ```json fences or has extra words."""
    s = (text or "").strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", s, re.S | re.I)
    if fenced:
        s = fenced.group(1)
    try:
        return json.loads(s)
    except (ValueError, TypeError):
        pass
    # last try: take the outermost [...] or {...}
    for open_c, close_c in (("[", "]"), ("{", "}")):
        a, b = s.find(open_c), s.rfind(close_c)
        if a != -1 and b > a:
            try:
                return json.loads(s[a:b + 1])
            except ValueError:
                continue
    raise LLMError("The AI returned an answer in an unexpected format. Please try again.")


def l2_normalize(vec):
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


# ---------------------------------------------------------------- Gemini

class GeminiProvider:
    BASE = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, api_key, model, embedding_model, embedding_dim, timeout=60):
        self.api_key = api_key
        self.model = model
        self.embedding_model = embedding_model
        self.embedding_dim = embedding_dim
        self.timeout = timeout

    # --- low level
    def _post(self, path, payload):
        if not self.api_key:
            raise LLMError("AI features are not set up yet: the server has no LLM_API_KEY.", 503)
        url = f"{self.BASE}/{path}"
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        response = None
        for attempt in range(2):  # at most one retry, never an endless loop
            try:
                response = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
            except requests.Timeout:
                if attempt == 0:
                    continue
                raise LLMError("The AI service took too long to answer. Please try again.", 504)
            except requests.RequestException:
                raise LLMError("Could not reach the AI service. Please try again in a moment.", 502)
            if response.status_code >= 500 and attempt == 0:
                time.sleep(1.5)
                continue
            break

        if response.status_code == 429:
            raise LLMError("The AI service is busy right now (rate limit). Please wait a minute and retry.", 429)
        if response.status_code >= 400:
            try:
                detail = response.json().get("error", {}).get("message", "")[:200]
            except ValueError:
                detail = ""
            log.warning("Gemini HTTP %s: %s", response.status_code, detail)
            if response.status_code in (401, 403):
                raise LLMError("The AI service rejected the server's API key. Please check LLM_API_KEY.", 503)
            if response.status_code == 404:
                raise LLMError("The configured AI model was not found. Please check LLM_MODEL.", 503)
            raise LLMError("The AI service could not handle this request.", 502)
        try:
            return response.json()
        except ValueError:
            raise LLMError("The AI service sent an unreadable response.", 502)

    # --- public
    def generate(self, messages, system=None, json_mode=False, temperature=0.4, purpose="", hints=None):
        """messages: [{"role": "user"|"assistant", "content": str}, ...]. Returns text."""
        payload = {
            "contents": [
                {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages
            ],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": 8192},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"

        data = self._post(f"models/{self.model}:generateContent", payload)
        try:
            candidate = data["candidates"][0]
            text = "".join(part.get("text", "") for part in candidate["content"]["parts"])
        except (KeyError, IndexError, TypeError):
            raise LLMError("The AI could not produce an answer for this request. Try rephrasing it.", 502)
        if not text.strip():
            raise LLMError("The AI returned an empty answer. Please try again.", 502)
        return text

    def embed(self, texts, task="RETRIEVAL_DOCUMENT"):
        """Return one normalised vector per text."""
        vectors = []
        for i in range(0, len(texts), 50):
            batch = texts[i:i + 50]
            payload = {"requests": [
                {
                    "model": f"models/{self.embedding_model}",
                    "content": {"parts": [{"text": t}]},
                    "taskType": task,
                    "outputDimensionality": self.embedding_dim,
                }
                for t in batch
            ]}
            data = self._post(f"models/{self.embedding_model}:batchEmbedContents", payload)
            try:
                vectors.extend(l2_normalize(e["values"]) for e in data["embeddings"])
            except (KeyError, TypeError):
                raise LLMError("The embedding service sent an unexpected response.", 502)
        if len(vectors) != len(texts):
            raise LLMError("The embedding service returned the wrong number of vectors.", 502)
        return vectors


# ---------------------------------------------------------------- Fake (tests only)

class FakeProvider:
    """Deterministic provider for automated tests and offline development.

    Enabled ONLY when LLM_PROVIDER=fake. It does not understand text: it builds canned
    answers from `hints`. Never use it in production.
    """

    dim = 256

    def generate(self, messages, system=None, json_mode=False, temperature=0.4, purpose="", hints=None):
        hints = hints or {}
        if purpose == "quiz":
            questions = []
            concept_names = hints.get("concepts") or ["Core idea", "Details", "Application"]
            for level in ("easy", "medium", "hard"):
                for i in range(hints.get("per_level", 3)):
                    n = len(questions) + 1
                    questions.append({
                        "question": f"Fake {level} question {n} about {hints.get('subject', 'the topic')}?",
                        "options": [f"Option A{n}", f"Option B{n}", f"Option C{n}", f"Option D{n}"],
                        "answer": f"Option A{n}",
                        "explanation": f"Option A{n} is correct because this is a fake explanation.",
                        "concept": concept_names[(n - 1) % len(concept_names)],
                        "difficulty": level,
                        "source_index": 1 if hints.get("has_sources") else None,
                    })
            return json.dumps(questions)
        if purpose == "tutor":
            sources = hints.get("sources") or []
            if not sources:
                return json.dumps({"answer": "The material does not contain enough information.",
                                   "used_sources": [], "sufficient": False})
            return json.dumps({"answer": "From the material: " + sources[0][:120],
                               "used_sources": [1], "sufficient": True})
        return "ok"

    def embed(self, texts, task="RETRIEVAL_DOCUMENT"):
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for token in re.findall(r"[a-z0-9]+", text.lower()):
                vec[zlib.crc32(token.encode()) % self.dim] += 1.0
            out.append(l2_normalize(vec))
        return out


# ---------------------------------------------------------------- factory

def get_llm():
    cfg = current_app.config
    cached = current_app.extensions.get("llm_provider")
    if cached is not None:
        return cached
    name = (cfg.get("LLM_PROVIDER") or "gemini").lower()
    if name == "fake":
        provider = FakeProvider()
    elif name == "gemini":
        provider = GeminiProvider(
            api_key=cfg.get("LLM_API_KEY", ""),
            model=cfg.get("LLM_MODEL"),
            embedding_model=cfg.get("EMBEDDING_MODEL"),
            embedding_dim=cfg.get("EMBEDDING_DIM"),
        )
    else:
        raise LLMError(f"Unknown LLM_PROVIDER '{name}'. Use 'gemini'.", 503)
    current_app.extensions["llm_provider"] = provider
    return provider
