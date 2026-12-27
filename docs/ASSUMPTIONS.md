# Architecture and assumptions
Browser (HTML/JS) -> FastAPI -> SQLite or PostgreSQL; `engine.py` runs rules, Isolation Forest and explanations.

- One account owns one shop; data is filtered by shop on every query.
- Discount rule: a line's discount above the shop's percentage limit; only the excess counts.
- Stock loss: system stock minus physical count, at cost.
- Excess stock: units above each product's maximum, at cost (tied-up capital).
- Anomaly cases carry no rupee amount. ML runs from 30 sale lines on quantity, discount rate, value and hour (UTC).

# Not built yet (from the deck or brief)
React/TypeScript/Tailwind front end, charts, landing page, profile, notifications, help pages, admin dashboard,
manual theme toggle, scheduled scans, versioned migrations, demand forecasting, multi-store, conversational assistant.
