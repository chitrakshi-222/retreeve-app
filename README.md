# Retreeve (Blooms)

An AI-powered personalised learning app. Learners add topics and notes, get spaced-repetition review dates,
upload study material, ask an AI tutor that answers **from their own documents with page citations**, take
**adaptive quizzes**, and get **explainable recommendations** based on a mastery / knowledge-gap model.

* **Frontend:** React 19 + Vite + Tailwind + Redux (folder `blooms/`)
* **Backend:** Python Flask REST API + SQLAlchemy + Alembic migrations (folder `backend/`)
* **Database:** PostgreSQL (SQLite only for local development and tests)
* **AI:** Google Gemini (text generation + embeddings), behind a small provider interface

## How the pieces fit

```
Browser (React)  --/api/*-->  Flask API  --> PostgreSQL (users, topics, documents, chunks + embeddings, quizzes, mastery...)
                                  |--> Gemini API (questions, tutor answers, embeddings)
```

Every record belongs to a user and **ownership is checked on the server** for every request
(`backend/app/utils/permissions.py`). The AI key exists only on the server.

## The four AI features

| Feature | What it does | Where |
|---|---|---|
| A. Recommendations | Scores every topic: `0.35 gap + 0.25 prerequisite readiness + 0.20 relevance + 0.10 recency + 0.10 preference`. Each result has a plain-language reason. Feedback (start / save / not relevant / completed) changes later results. | `services/recommendation_service.py` |
| B. Knowledge gaps | Mastery = recent weighted accuracy x evidence confidence. Detects low mastery, unassessed topics, prerequisite gaps, declining results and stale knowledge. | `services/mastery_service.py` |
| C. RAG tutor | PDF/TXT upload -> text per page -> overlapping chunks -> embeddings -> cosine search limited to the user's own documents -> grounded answer with citations. Says so when the material is not enough. | `services/document_ingestion_service.py`, `api/tutor.py` |
| D. Adaptive quiz | AI writes a pool of easy/medium/hard MCQs; one question is served at a time; difficulty moves up after 2 correct, down after 2 wrong (configurable). Results feed mastery, gaps and recommendations. | `services/adaptive_quiz_service.py`, `api/quizzes.py` |

## Run it locally

### 1. Backend
```bash
cd backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # then edit .env (add LLM_API_KEY for AI features)
flask --app run db upgrade        # creates the tables (use "db migrate" first if you changed models)
python run.py                     # http://localhost:5000/health
```

### 2. Frontend
```bash
cd blooms
npm install
npm run dev                       # http://localhost:5173  (Vite forwards /api to Flask)
```

### 3. Tests
```bash
cd backend
pytest
```
Tests use `LLM_PROVIDER=fake`, so they need no internet or API key.

## Environment variables (backend)

| Name | Purpose |
|---|---|
| `FLASK_ENV` | `development` locally, `production` on Render |
| `SECRET_KEY` | Signs the login cookie. Long random text. Required in production |
| `DATABASE_URL` | PostgreSQL connection string. Empty locally = SQLite file |
| `FRONTEND_ORIGIN` | Website address allowed to call the API (CORS) |
| `LLM_PROVIDER` | `gemini` (default). `fake` is for tests only |
| `LLM_API_KEY` | Gemini API key (never commit it) |
| `LLM_MODEL` | Text model name, default `gemini-3.5-flash-lite`. Change it if your account lists another model |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | Default `gemini-embedding-001` / `768` |

Do **not** put secrets in `VITE_` variables: anything named `VITE_*` ends up in the public JavaScript.

## Database migrations
Models live in `backend/app/models/`. After changing a model:
```bash
flask --app run db migrate -m "describe the change"
flask --app run db upgrade
```
Commit the `backend/migrations/` folder. In production the start command runs `db upgrade` automatically.

## Deployment
See **DEPLOY.md** (GitHub + Render + Neon PostgreSQL).

## Known limitations (honest list)
* The recommender is a transparent rule-based scorer, **not a trained ML model**: there is not enough real interaction data to train one honestly. There is no "learning goals" screen yet, so the star (important) flag is used as the relevance signal.
* Embeddings are stored as JSON in PostgreSQL and searched with NumPy. This is fine for a few thousand chunks; for much larger libraries move to `pgvector`.
* Uploaded files are stored inside PostgreSQL (10 MB limit, 15 documents per user) so they survive redeploys without extra services. Scanned (image-only) PDFs are not supported.
* Documents are processed inside the upload request (no background worker). Large files take longer.
* Rate limits for AI endpoints are kept in server memory (per process).
* Email reminders from the old app are not included (Render's free tier blocks SMTP ports).
* Free hosting tiers sleep when idle; the first request can take about a minute.
