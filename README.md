# InvenTrack
AI-powered loss prevention for small shops: detect, investigate, quantify, recommend, verify.

## Features
Billing with stock updates, product management and CSV import, physical stock counts, discount policy,
low-stock markers, evidence-linked loss cases, Isolation Forest anomaly flags, optional LLM explanations,
case review with recurrence count, search, CSV export, owner and staff roles, audit log (database only).

## Stack
Python, FastAPI, SQLAlchemy, scikit-learn, SQLite/PostgreSQL, plain HTML/CSS/JS (no build step, so no package.json).

## Run locally (Python 3.10+)
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r backend/requirements.txt
    uvicorn app.main:app --app-dir backend
Open http://127.0.0.1:8000

Demo data: set `DEMO_PASSWORD` (8+ characters), run `python database/seed.py` once, sign in as `owner@demo.example`.

## Environment
See `.env.example`. The file is not loaded automatically: export the variables in your shell or host.
`SECRET_KEY` (long random string; if unset, logins reset on restart), `DATABASE_URL`, and optionally
`ANTHROPIC_API_KEY` / `LLM_MODEL` for AI explanations (paid API; case evidence is sent to the provider).

## Tests
    pytest tests
    python tests/evaluate_model.py
The evaluation uses easily separable synthetic data. It checks the pipeline, not real-world precision or recall.

## Deploy (Render + Neon)
1. Create a Neon PostgreSQL database and copy its connection string.
2. Push this repository to GitHub, then create a Render Blueprint from it.
3. Set `DATABASE_URL` when asked. Tables are created on first start.
The page and API share one origin, so CORS is not needed. Free tiers have usage limits, idle services sleep,
and terms can change; check current pricing before relying on them.

## Upload to GitHub
    git init && git add . && git commit -m "InvenTrack"
    git remote add origin <your-repo-url> && git push -u origin HEAD

## Screenshots
Seed the demo data, open the Losses page and save images under `docs/`.

## Known limitations
No login rate limiting, password reset or invoice cancellation/returns. PostgreSQL and the live LLM call are untested.
More: `docs/ASSUMPTIONS.md`, API: `docs/API.md`.
