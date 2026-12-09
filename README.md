<div align="center">

# 📚 Knowledge Bank

**Textbook PDF ingestion and chapter-grounded test generation powered by FastAPI, PostgreSQL, and Gemini.**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.165%2B-009688?logo=fastapi&logoColor=white)](main.py)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-SQLAlchemy%20Async-4169E1?logo=postgresql&logoColor=white)](app/db.py)
[![LangChain](https://img.shields.io/badge/LangChain-1.5%2B-1C3C3C?logo=langchain&logoColor=white)](app/services/chat_agent.py)
[![GitHub Repo](https://img.shields.io/badge/GitHub-Disha--Learning%2Fknowledge--bank-181717?logo=github&logoColor=white)](https://github.com/Disha-Learning/knowledge-bank)

[What It Does](#-what-it-does) · [Architecture](#-architecture) · [Quick Start](#-quick-start) · [API Reference](#-api-reference) · [Project Structure](#-project-structure)

</div>

---

## 🎯 What It Does

Knowledge Bank ingests textbook PDFs, detects chapter boundaries via Markdown headings, strips HTML/Markdown/PDF glyph noise, and stores each chapter as plain text in PostgreSQL. A LangChain + Gemini tutor agent (`create_agent`) answers conversational turns and generates chapter-grounded practice questions and MCQs while tracking per-turn token usage and response latency. FastAPI also serves a zero-build, mobile-friendly HTML/CSS/JS test-builder UI directly at `/`.

> [!IMPORTANT]
> - **In-memory conversation state:** [`chat_agent.py`](app/services/chat_agent.py) uses LangGraph `InMemorySaver` and [`questions_service.py`](app/services/questions_service.py) tracks active chapters per `session_id` in process memory—server restarts clear chat history.
> - **Schema updates:** [`main.py`](main.py) runs `Base.metadata.create_all` on boot, which creates missing tables (`books`, `chapters`, `questions`) but does not alter existing columns.
> - **PDF validation & model ID:** [`validate_pdf`](app/services/pdf_parser.py) currently enforces the `%PDF` magic-byte header (password and scanned-text checks are commented out), and [`chat_agent.py`](app/services/chat_agent.py) targets `google_genai:gemini-3.5-flash-lite`.

## ✨ Features

| Feature | Implementation |
|---|---|
| 📄 **PDF Chapter Ingestion** | Parses PDFs with PyMuPDF / `pymupdf4llm`, splits chapters by `#` headings, and strips HTML, Markdown, newlines, and PUA glyphs before saving. |
| 🤖 **Chapter-Grounded Test AI** | Injects `<chapter>` text on the first turn (or chapter switch) for a `session_id` and follows [`tutor.md`](app/prompts/tutor.md) for questions, MCQs, and greetings. |
| 📊 **Token & Latency Telemetry** | Returns `input_tokens`, `output_tokens`, `cached_tokens`, `total_tokens`, and `response_time_ms` in every `POST /questions/ask` response. |
| 💬 **Built-in Web UI** | Zero-build static HTML/CSS/JS app served at `/` with dark/light themes, mobile drawer navigation, PDF upload modal, and a side-by-side chapter reader. |

## 🏗 Architecture

```mermaid
flowchart LR
    UI["Web UI / Client"] -->|"GET / & /static/*"| Static["StaticFiles (static/)"]
    UI -->|"POST /books/ingest & GET /books/"| Books["books.py -> books_service"]
    UI -->|"GET /chapters/ & /content/{id}"| Chapters["chapters.py -> chapters_service"]
    UI -->|"POST /questions/ask"| Questions["questions.py -> questions_service"]

    Books --> Parser["pdf_parser.py (PyMuPDF + cleaner)"]
    Books --> DB[("PostgreSQL (AsyncSessionLocal)")]
    Chapters --> DB
    Questions --> Chapters
    Questions --> Agent["chat_agent.py (LangGraph + InMemorySaver)"]
    Agent --> Gemini["Google Gemini API"]
```

| Layer | Module | Responsibility |
|---|---|---|
| Entry & Static | [`main.py`](main.py) | Lifespan DB table creation, `no-store` cache headers for `/static/*`, router mounting, serves `static/index.html` at `/`. |
| Routers | [`app/routers/`](app/routers) | FastAPI route handlers for `/books`, `/chapters`, and `/questions`. |
| Services | [`app/services/`](app/services) | PDF parsing/cleaning, async DB queries, and LangGraph agent invocation + token tracking. |
| Prompts | [`app/prompts/tutor.md`](app/prompts/tutor.md) | System instructions for question generation, MCQs, boundaries, and casual greetings. |
| Persistence | [`app/models.py`](app/models.py) | SQLAlchemy ORM models (`Book`, `Chapter`, `Question`) with `DefaultMixin` audit fields. |

## 🚀 Quick Start

### 1. Prerequisites

- **Python 3.12+** (`.python-version`: `3.12`)
- **uv** (or `pip` with `pyproject.toml`)
- **PostgreSQL** database accessible over `psycopg` async driver
- **Google Gemini API key**

### 2. Environment

Create a `.env` file in the repository root. Both variables in [`app/config.py`](app/config.py) are **required** (neither has a default):

```env
GEMINI_API_KEY=your_google_gemini_api_key
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/knowledge_bank
```

### 3. Install & Run

```powershell
# Install dependencies into .venv
uv sync

# Start the development server (default port 8000)
uv run fastapi dev main.py
```

Or run Uvicorn directly:

```powershell
.\.venv\Scripts\uvicorn.exe main:app --reload
```

Open **`http://127.0.0.1:8000/`** for the web UI, or **`http://127.0.0.1:8000/docs`** for Swagger UI.

### 4. Verify It Works

List books or ingest a textbook PDF:

```bash
curl --location "http://127.0.0.1:8000/books/?page=1&size=10"
```

Expected response shape (`GlobalResponse`):

```json
{"success":true,"data":[],"error":null,"trace_id":null}
```

Ask the AI to generate a question from an ingested chapter (`chapter_id: 1`):

```bash
curl --location "http://127.0.0.1:8000/questions/ask" \
  --header "Content-Type: application/json" \
  --data '{"input":"Generate 2 short questions","session_id":"demo-1","chapter_id":1}'
```

Expected response shape:

```json
{
  "success": true,
  "data": {
    "answer": "1. ...",
    "input_tokens": 1200,
    "output_tokens": 45,
    "cached_tokens": 0,
    "total_tokens": 1245,
    "response_time_ms": 840
  },
  "error": null,
  "trace_id": null
}
```

## 📡 API Reference

All endpoints wrap results in `GlobalResponse[T]` (`success`, `data`, `error`, `trace_id`).

<details open>
<summary><strong>Questions &amp; AI — <code>/questions</code></strong></summary>

| Method | Path | Request | Response `data` |
|---|---|---|---|
| `POST` | `/questions/ask` | JSON `AskAIRequest`: `input` (`str`), `session_id` (`str`), `chapter_id` (`int`) | `AskAIResponse`: `answer`, `input_tokens`, `output_tokens`, `cached_tokens`, `total_tokens`, `response_time_ms` |

</details>

<details>
<summary><strong>Books — <code>/books</code></strong></summary>

| Method | Path | Request | Response `data` |
|---|---|---|---|
| `GET` | `/books/` | Query: `page` (`1`), `size` (`10`), `subject` (optional), `grade` (optional) | `list[BookOut]` (`id`, `name`, `subject`, `grade`) |
| `POST` | `/books/ingest` | Multipart form: `file` (PDF), `name` (`str`), `subject` (optional), `grade` (optional) | `list[tuple[str, int]]` (chapter title, 0-based start page) |

</details>

<details>
<summary><strong>Chapters &amp; UI — <code>/chapters</code> &amp; <code>/</code></strong></summary>

| Method | Path | Request | Response `data` / Output |
|---|---|---|---|
| `GET` | `/chapters/` | Query: `book_id` (`int \| None`) | `list[ChapterOut]` (`id`, `name`) |
| `GET` | `/chapters/content/{chapter_id}` | Path: `chapter_id` (`int`) | `str` (cleaned plain-text chapter content) |
| `GET` | `/` | — | Serves [`static/index.html`](static/index.html) |

</details>

## 🧰 Tech Stack

| Component | Package / Technology |
|---|---|
| Web Framework | FastAPI (`>=0.165.0`), Uvicorn (`>=0.54.0`), Pydantic Settings (`>=2.16.3`) |
| Database & ORM | PostgreSQL, SQLAlchemy Async (`>=2.1.9`), `psycopg[binary]` (`>=3.3.9`), Alembic (`>=1.20.1`) |
| PDF Processing | PyMuPDF (`>=2.2`), `pymupdf-layout` (`>=2.2`), `pymupdf4llm` (`>=2.2`) |
| AI Orchestration | LangChain (`>=1.5.2`), `langchain-google-genai` (`>=4.5.3`), LangGraph `InMemorySaver` |
| Frontend | Vanilla HTML, CSS, JavaScript ([`static/`](static)) |

## 📁 Project Structure

```text
knowledge-bank/
├── main.py                        # FastAPI app, DB lifespan init, static mount
├── pyproject.toml                 # Dependencies & Python >=3.12 constraint
├── app/
│   ├── config.py                  # Required env settings (.env)
│   ├── db.py                      # Async SQLAlchemy engine & session factory
│   ├── models.py                  # Book, Chapter, Question ORM models
│   ├── schemas.py                 # Request/response Pydantic schemas
│   ├── prompts/
│   │   ├── loader.py              # Cached Markdown prompt loader
│   │   └── tutor.md               # Tutor & question-generation prompt
│   ├── routers/
│   │   ├── books.py               # /books endpoints
│   │   ├── chapters.py            # /chapters endpoints
│   │   └── questions.py           # /questions/ask endpoint
│   └── services/
│       ├── books_service.py       # Book listing & PDF chapter persistence
│       ├── chapters_service.py    # Chapter listing & text retrieval
│       ├── chat_agent.py          # Gemini model + LangGraph agent
│       ├── pdf_parser.py          # PDF validation, TOC extraction, text cleaner
│       └── questions_service.py   # Session chapter injection, token & time metrics
└── static/
    ├── index.html                 # Test-builder UI markup
    ├── styles.css                 # Slate/cobalt theme & mobile layout
    └── app.js                     # Client state, reader pane, PDF upload, chat
```

## 🔧 Development

No test suite directory or CI workflow is configured yet; syntax and import checks can be run with:

```powershell
# Verify Python modules & ORM mappers
uv run python -c "from sqlalchemy.orm import configure_mappers; import main, app.models; configure_mappers()"

# Verify frontend JavaScript syntax (requires Node.js)
node --check static/app.js
```
