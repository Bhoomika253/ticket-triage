# Ticket Triage Assistant

## Project Summary

**Ticket Triage Assistant** is a full-stack web application that helps customer support teams automatically classify, prioritize, analyze sentiment for, route, and draft safe first responses to incoming support tickets using Google Gemini.

Agents can paste individual tickets (up to 2,000 characters), upload batches via CSV, or test with 35 bundled fast-food, e-commerce, and fintech tickets. Every triaged ticket is persisted in SQLite and visualized in a filterable dashboard with live Chart.js volume breakdowns.

---

## Tech Stack

- **Backend:** Python, FastAPI, Pydantic, SQLite
- **AI / LLM:** Google Gemini via `google-genai` SDK (`gemini-3.8-flash` default, configurable via `.env`)
- **Configuration:** `python-dotenv`
- **Frontend:** Plain HTML5, CSS3, Vanilla JavaScript, Chart.js (with DOM `textContent` escaping to prevent XSS)
- **Server:** Uvicorn

---

## Setup Steps

1. **Clone the repository and open the project folder:**
   ```powershell
   git clone https://github.com/<your-username>/<your-repo>.git
   cd Ticket_Triage
   ```

2. **Create and activate a virtual environment:**
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
   *(On macOS/Linux: `python3 -m venv venv && source venv/bin/activate`)*

3. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

4. **Create your `.env` file from the example template:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` and add your Gemini API key:
   ```env
   GEMINI_API_KEY=your_actual_gemini_api_key
   GEMINI_MODEL=gemini-3.8-flash
   ```

5. **Run the web application:**
   ```powershell
   uvicorn app.main:app --reload
   ```
   Open `http://127.0.0.1:8000` in your browser.

---

## How a Ticket Flows

1. **Input & Validation:**
   - A support agent pastes a single ticket (`subject` + `body`, max 2,000 characters validated on both frontend and backend via `SingleTicketRequest`), uploads a UTF-8 CSV (`id, subject, body`), or clicks **Load sample tickets** (`data/sample_tickets.csv`).
2. **AI Triage (`app/triage.py`):**
   - `triage_ticket()` sends a single strict-JSON prompt to Gemini (`temperature=0.1`) specifying allowed values and reply safety rules (drafted replies must never claim a refund, credit, or fix is already completed).
   - The response is parsed and validated against the Pydantic `TriageResult` schema (`category`, `priority`, `sentiment`, `team`, `reply`).
   - Malformed JSON or schema-validation failures are retried up to **3 times**; HTTP 429 / quota rate-limit errors trigger **exponential backoff with jitter**.
   - During CSV/sample batches, individual ticket failures are recorded in `failed` without stopping the remaining rows.
3. **Persistence (`app/database.py`):**
   - Validated results are stored in `tickets.db` (SQLite) with timestamps and source metadata (`manual`, `csv`, or `sample`).
4. **Dashboard & Agent Actions (`static/app.js`):**
   - Triaged tickets appear in the results table (all user and model text rendered via `textContent` to prevent XSS).
   - Agents can filter by `category`, `priority`, and `team`, inspect live Chart.js bar charts for volume by category and priority, **Copy** the drafted reply, or **Edit** and save an updated reply back to SQLite (`PATCH /api/tickets/{id}/reply`).

---

## Accuracy

## Accuracy

Tested on 20 labeled tickets (labels drafted with AI and reviewed by me).

| Field       | Baseline | After prompt tuning |
|-------------|----------|---------------------|
| Category    | 95%      | 100%                |
| Priority    | 75%      | 100%                |
| Team        | 95%      | 100%                |
| Sentiment   | 65%      | 80%                 |
| All correct | 40%      | 80%                 |

**Limitations:** The prompt was tuned using these same 20 tickets, so
real-world accuracy is likely lower. Sentiment is the weakest field,
because the line between "Neutral" and "Frustrated" is subjective.
AI-drafted replies should be reviewed by an agent before sending.

**Model:** gemini-3.5-flash-lite

### Evaluation Scores *(update with your run)*

- **Dataset:** `data/test_labeled.csv` (`<N>` tickets)
- **Model:** `gemini-3.8-flash`

| Field | Correct / Total | Accuracy |
| :--- | :--- | :--- |
| `category` | `<X>/<N>` | `<XX.X>%` |
| `priority` | `<X>/<N>` | `<XX.X>%` |
| `sentiment` | `<X>/<N>` | `<XX.X>%` |
| `team` | `<X>/<N>` | `<XX.X>%` |
| **Exact Match (all 4 fields)** | `<X>/<N>` | `<XX.X>%` |
