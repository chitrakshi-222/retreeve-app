# Deploying Retreeve: GitHub + Neon (database) + Render (backend and website)

Architecture on the internet:

```
Browser -> Render Static Site (React)  --/api/* rewrite-->  Render Web Service (Flask)  -->  Neon PostgreSQL
                                                                         \--> Gemini API
```
The website and the API look like ONE address to the browser, so login cookies and CORS just work.

> Why Neon and not Render's own database? Render's free PostgreSQL **expires 30 days after creation**
> (then it is deleted after a 14-day grace period). Neon's free database does not have that expiry
> (check Neon's current free-plan terms when you sign up). Any PostgreSQL works, because the app only needs `DATABASE_URL`.

## 0. Before you start
* Rotate (replace) any old Appwrite API key and SMTP password you ever put in a `.env`: treat them as leaked.
* Create a free Gemini key: https://aistudio.google.com/apikey
* Run everything locally once (README) so you know it works.

## 1. Put the code on GitHub
```bash
cd retreeve-main
git init
git add .
git status            # CHECK: no ".env", no "venv", no "node_modules", no "dev.db" in the list
git commit -m "Retreeve: Flask backend + React frontend"
git branch -M main
git remote add origin https://github.com/<your-username>/retreeve.git
git push -u origin main
```
The `backend/migrations/` folder MUST be in the commit (it creates the tables on the server).

## 2. Create the database (Neon)
1. neon.tech -> sign up -> **Create project** (any name, pick a region close to Render's region, e.g. Singapore).
2. Copy the **connection string** (it starts with `postgresql://`). Keep it secret. This is your `DATABASE_URL`.

## 3. Backend on Render (Web Service)
Render dashboard -> **New -> Web Service** -> connect the GitHub repo, then:

| Setting | Value |
|---|---|
| Root Directory | `backend` |
| Runtime | Python 3 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `flask --app run db upgrade && gunicorn run:app --workers 2 --timeout 120` |
| Instance type | Free |
| Health Check Path | `/health` |

**Environment variables** (Environment tab):

| Key | Value |
|---|---|
| `FLASK_ENV` | `production` |
| `SECRET_KEY` | output of `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DATABASE_URL` | the Neon connection string |
| `LLM_API_KEY` | your Gemini key |
| `LLM_MODEL` | `gemini-3.5-flash-lite` (change if AI Studio shows a different model for your account) |
| `PYTHON_VERSION` | `3.12.3` |
| `FRONTEND_ORIGIN` | (add in step 5, after the website exists) |

Deploy. When it says "Live", open `https://<your-backend>.onrender.com/health`.
You should see `{"database":"ok","status":"ok"}`.

## 4. Website on Render (Static Site)
**New -> Static Site** -> same repo:

| Setting | Value |
|---|---|
| Root Directory | `blooms` |
| Build Command | `npm install && npm run build` |
| Publish Directory | `dist` |
| Environment variable | `NODE_VERSION` = `22` (Vite 7 needs a recent Node) |

Then open the site's **Redirects/Rewrites** tab and add these rules **in this order**:

| # | Source | Destination | Action |
|---|---|---|---|
| 1 | `/api/*` | `https://<your-backend>.onrender.com/api/*` | **Rewrite** |
| 2 | `/*` | `/index.html` | **Rewrite** |

Rule 1 sends API calls to Flask. Rule 2 makes React Router links (like `/dashboard`) work after a refresh.

## 5. Connect them
Backend service -> Environment -> set `FRONTEND_ORIGIN` = your static site URL (e.g. `https://retreeve.onrender.com`) -> save (it redeploys).

## 6. Smoke test on the live URL
1. Sign up, refresh the page (you stay logged in), log out, log in.
2. Add a topic, write notes, change status.
3. Take a topic test (AI). If you see "AI is not set up", check `LLM_API_KEY`.
4. AI Tutor: upload a text-based PDF, wait for `ready`, ask a question, click a source link.
5. Quiz: start a quiz on a topic, finish it, open **Insights**.
6. Create a second account: it must not see the first account's topics or documents.
7. Trigger a redeploy (Manual Deploy) and confirm topics and documents are still there.

## 7. Updating later
`git add . && git commit -m "..." && git push` and Render redeploys automatically.
If you change a model: run `flask --app run db migrate -m "..."` locally, commit `backend/migrations/`, push.

## 8. Backup and rollback
* Rollback code: Render -> service -> **Events/Deploys** -> choose an earlier deploy -> Rollback.
* Backup data: `pg_dump "<DATABASE_URL>" > backup.sql` (keep it private). Free databases may not have automatic backups.

## Troubleshooting
| Problem | Likely cause / fix |
|---|---|
| First page load takes ~1 minute | Free web services sleep after 15 min idle. Open `/health` once to wake it |
| Login works but refresh logs you out | The `/api/*` rewrite is missing or pointing to a wrong URL |
| `{"error":"Internal server error"}` on every call | Open Render logs. Often a missing migration or wrong `DATABASE_URL` |
| "The configured AI model was not found" | Set `LLM_MODEL` to a model name listed in Google AI Studio |
| "AI service busy (rate limit)" | Free Gemini quota: wait a minute |
| Upload says file too large | Limit is 10 MB |
| `flask db upgrade` fails on start | Make sure `backend/migrations/` is committed |
