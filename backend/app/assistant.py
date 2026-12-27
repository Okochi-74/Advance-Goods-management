import os
import re
from pathlib import Path
import httpx

# Load optional backend/.env without requiring an extra package.
_env_file = Path(__file__).resolve().parents[1] / ".env"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _key, _value = _line.split("=", 1)
            os.environ.setdefault(_key.strip(), _value.strip().strip('"').strip("'"))

SYSTEM_PROMPT = """You are InvenTrack Assistant, a helpful general-purpose assistant built into an inventory and billing application.
Answer general questions naturally and accurately, not only inventory questions.
For InvenTrack questions, use the supplied store data and never invent figures.
If data is unavailable, say so clearly. Distinguish estimates from confirmed facts.
Be concise, friendly, and avoid repeating previous answers. Use simple language.
Do not claim to have performed actions in the application. You can explain how the user can do them.
"""

async def answer_assistant(question: str, history: list, store_context: dict) -> str:
    question = question.strip()
    if not question:
        return "Please type a question and I'll help."

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"

    if api_key:
        messages = [{"role": "system", "content": SYSTEM_PROMPT + "\n\nCurrent store data (JSON): " + str(store_context)}]
        for item in history[-10:]:
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            content = str(item.get("content", ""))[:3000]
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": question[:4000]})
        try:
            async with httpx.AsyncClient(timeout=35) as client:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={"model": model, "messages": messages, "temperature": 0.5, "max_tokens": 700},
                )
            response.raise_for_status()
            result = response.json()["choices"][0]["message"]["content"].strip()
            return result or "I couldn't generate a response just now. Please try asking in a different way."
        except httpx.TimeoutException:
            return "The AI service took too long to respond. Please try again."
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401:
                return "The AI API key was rejected. Please check OPENAI_API_KEY in your server environment."
            if exc.response.status_code == 429:
                return "The AI service is rate-limited or out of available quota. Please check your API usage and billing."
            return f"The AI service returned an error ({exc.response.status_code}). Please check the server configuration."
        except (KeyError, ValueError, TypeError):
            return "The AI service returned an unexpected response. Please try again."
        except httpx.HTTPError:
            return "I couldn't connect to the AI service. Check your internet connection and try again."

    q = question.lower()
    products = store_context.get("products", [])
    low = store_context.get("low_stock_products", [])
    invoices = store_context.get("invoice_count", 0)
    revenue = store_context.get("revenue_inr", 0)
    cases = store_context.get("open_cases", 0)
    impact = store_context.get("potential_impact_inr", 0)

    if re.search(r"\b(low stock|stock|inventory|product|products|reorder)\b", q):
        if low:
            names = ", ".join(f'{p["name"]} ({p["stock"]} left)' for p in low[:12])
            return f"There are {len(low)} low-stock product(s): {names}. Check their reorder levels before placing a purchase order."
        return f"There are {len(products)} products in your store and none are currently at or below their reorder level."
    if re.search(r"\b(revenue|sales|turnover|income)\b", q):
        return f"Recorded revenue is ₹{revenue:,.2f} across {invoices} invoice(s). This is based on invoices currently saved in this store."
    if re.search(r"\b(loss|case|risk|exception|review)\b", q):
        return f"There are {cases} open review case(s), with a combined estimated potential impact of ₹{impact:,.2f}. This is an estimate, not confirmed loss."
    if re.search(r"\b(hello|hi|hey|good morning|good afternoon|good evening)\b", q):
        return "Hello! I'm InvenTrack Assistant. I can help explain inventory, billing, sales, loss reviews, or answer general questions. What would you like to know?"
    if re.search(r"\b(what can you do|help|capabilities)\b", q):
        return "I can explain InvenTrack features and help interpret your store's product, stock, invoice, revenue, and review-case data. For open-ended general questions, configure OPENAI_API_KEY in the backend environment to enable the connected AI model."
    return ("I can answer store questions using your live InvenTrack data, but general-purpose AI is not configured yet. "
            "To enable general questions and natural follow-ups, set OPENAI_API_KEY in the backend environment and restart the server. "
            "No API key is stored in the project files.")
