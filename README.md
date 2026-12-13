<div align="center">

# 📚 Knowledge Bank

**Textbook PDF ingestion, bulk chapter-grounded question generation, and a searchable Question Bank powered by FastAPI, PostgreSQL, and Gemini.**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.165%2B-009688?logo=fastapi&logoColor=white)](main.py)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-SQLAlchemy%20Async-4169E1?logo=postgresql&logoColor=white)](app/db.py)
[![LangChain](https://img.shields.io/badge/LangChain-1.5%2B-1C3C3C?logo=langchain&logoColor=white)](app/services/chat_agent.py)

[What It Does](#-what-it-does) · [Architecture](#-architecture) · [Quick Start](#-quick-start) · [API Reference](#-api-reference) · [Project Structure](#-project-structure)

</div>

---

## 🎯 What It Does

Knowledge Bank ingests textbook PDFs, detects chapter boundaries via Markdown headings, strips HTML, Markdown, and PDF glyph noise, and stores each chapter as plain text in PostgreSQL. On generation, a structured LangChain + Gemini agent produces `mcq`, `short_answer`, and `long_answer` questions across `easy`, `medium`, and `hard` difficulties grounded strictly in the chapter text and saves them in the database. FastAPI also serves a zero-build web interface at `/` for uploading textbooks, generating questions across chapters in parallel, browsing saved questions, and reading extracted chapters.

> [!IMPORTANT]
> - **Schema setup:** [`main.py`](main.py) runs `Base.metadata.create_all` on startup, which creates missing tables (`books`, `chapters`, `questions`) but does not alter existing columns.
> - **PDF extraction & checks:** [`validate_pdf`](app/services/pdf_parser.py) checks `%PDF` magic bytes (password and scanned-text checks are commented out), [`get_chapter_list`](app/services/pdf_parser.py) splits on `#` Markdown headings, and `strip_html_and_markdown` collapses whitespace into single spaces.
> - **Model configuration:** [`chat_agent.py`](app/services/chat_agent.py) targets `google_genai:gemini-3.5-flash-lite` using structured `QuestionSet` output and [`tutor.md`](app/prompts/tutor.md).

## ✨ Features

| Feature | Implementation |
|---|---|
| 📄 **PDF Chapter Ingestion** | Converts PDFs with PyMuPDF and `pymupdf4llm`, detects chapter headings, strips markup/noise and `0x00` bytes, and stores `Book` + `Chapter` rows. |
| 🧠 **Structured Question Generation** | Generates typed `QuestionSet` batches (`mcq`, `short_answer`, `long_answer` × `easy`, `medium`, `hard`) strictly from `<chapter>` text and persists them to `questions`. |
| 🔍 **Filterable Question Bank** | Paginated retrieval (`GET /questions/`) filterable by textbook, chapter, difficulty, and question type. |
| 📊 **Per-Chapter Token & Timing Response** | Returns `input_tokens`, `output_tokens`, `cached_tokens`, `total_tokens`, and `response_time_ms` in every `POST /questions/generate` response. |
| 🖥️ **Disha Learning Web UI** | Vanilla HTML/CSS/JS workspace at `/` with light/dark mode, parallel multi-chapter upload progress, returned-question summaries, print/copy tools, mobile bottom navigation, and a Chapter Reader drawer. |

## 🏗 Architecture

```mermaid
flowchart LR
    UI["Web UI / Client"] -->|"GET / and /static/*"| Static["StaticFiles (static/)"]
    UI -->|"POST /books/ingest and GET /books/"| Books["books.py -> books_service"]
    UI -->|"GET /chapters/ and /content/id"| Chapters["chapters.py -> chapters_service"]
    UI -->|"POST /questions/generate and GET /questions/"| Questions["questions.py -> questions_service"]

    Books --> Parser["pdf_parser.py (PyMuPDF + cleaner)"]
    Books --> DB[("PostgreSQL (AsyncSessionLocal)")]
    Chapters --> DB
    Questions --> Chapters
    Questions --> DB
    Questions --> Agent["chat_agent.py (create_agent -> QuestionSet)"]
    Agent --> Gemini["Google Gemini API"]
```

| Layer | Module | Responsibility |
|---|---|---|
| Entry & Static | [`main.py`](main.py) | Lifespan table creation, `no-store` headers on `/` and `/static/*`, router registration, serves `static/index.html` at `/`. |
| Routers | [`app/routers/`](app/routers) | FastAPI route handlers for `/books`, `/chapters`, and `/questions`. |
| Services | [`app/services/`](app/services) | PDF parsing/cleaning, async DB queries, `0x00` byte sanitization, structured LLM generation, and token metrics. |
| Enums & Schemas | [`app/enums.py`](app/enums.py), [`app/schemas.py`](app/schemas.py) | `QuestionDifficulty`, `QuestionType`, `GlobalResponse`, and request/response Pydantic models. |
| Prompts | [`app/prompts/tutor.md`](app/prompts/tutor.md) | Bulk generation instructions across question types, difficulties, MCQ formatting, and grounding rules. |
| Persistence | [`app/models.py`](app/models.py) | SQLAlchemy ORM models (`Book`, `Chapter`, `Question`) with `DefaultMixin` audit timestamps and `SAEnum` fields. |

## 🚀 Quick Start

### 1. Prerequisites

- **Python 3.12+** (`.python-version`: `3.12`)
- **uv** (or another tool installing from `pyproject.toml`)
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

List ingested textbooks:

```bash
curl --location "http://127.0.0.1:8000/books/?page=1&size=10"
```

Expected response shape (`GlobalResponse`):

```json
{"success":true,"data":[],"error":null,"trace_id":null}
```

Generate questions for an ingested chapter (`chapter_id: 1`):

```bash
curl --location "http://127.0.0.1:8000/questions/generate" \
  --header "Content-Type: application/json" \
  --data '{"chapter_id":1}'
```

Expected response shape:

```json
{
  "success": true,
  "data": {
    "questions": [
      {
        "difficulty": "easy",
        "type": "mcq",
        "question": "...\nA. ...\nB. ...\nC. ...\nD. ...",
        "answer": "B. ..."
      }
    ],
    "input_tokens": 3200,
    "output_tokens": 1850,
    "cached_tokens": 0,
    "total_tokens": 5050,
    "response_time_ms": 4200
  },
  "error": null,
  "trace_id": null
}
```

## 📡 API Reference

All API endpoints wrap results in `GlobalResponse[T]` (`success`, `data`, `error`, `trace_id`).

<details open>
<summary><strong>Questions — <code>/questions</code></strong></summary>

| Method | Path | Request | Response `data` |
|---|---|---|---|
| `GET` | `/questions/` | Query: `page` (`1`), `size` (`20`), `chapter_id`, `book_id`, `difficulty` (`easy`\|`medium`\|`hard`), `type` (`mcq`\|`short_answer`\|`long_answer`) | `list[QuestionOut]` (`id`, `chapter_id`, `difficulty`, `type`, `question`, `answer`) |
| `POST` | `/questions/generate` | JSON `GenerateQuestionsRequest`: `chapter_id` (`int`) | `GenerateQuestionsResponse` (`questions`, `input_tokens`, `output_tokens`, `cached_tokens`, `total_tokens`, `response_time_ms`) |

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
| `GET` | `/chapters/content/{chapter_id}` | Path: `chapter_id` (`int`) | `str` (cleaned chapter text) |
| `GET` | `/` | — | Serves [`static/index.html`](static/index.html) |

</details>

## 🧰 Tech Stack

| Component | Package / Technology |
|---|---|
| Web Framework | FastAPI (`>=0.165.0`), Uvicorn (`>=0.54.0`), Pydantic Settings (`>=2.16.3`) |
| Database & ORM | PostgreSQL, SQLAlchemy Async (`>=2.1.9`), `psycopg[binary]` (`>=3.3.9`), Alembic (`>=1.20.1`) |
| PDF Processing | PyMuPDF (`>=2.2`), `pymupdf-layout` (`>=2.2`), `pymupdf4llm` (`>=2.2`) |
| AI Orchestration | LangChain (`>=1.5.2`), `langchain-google-genai` (`>=4.5.3`) |
| Frontend | Vanilla HTML, CSS, JavaScript ([`static/`](static)) |

## 📁 Project Structure

```text
knowledge-bank/
├── main.py                        # FastAPI app, DB lifespan init, static mount
├── pyproject.toml                 # Dependencies & Python >=3.12 constraint
├── app/
│   ├── config.py                  # Required env settings (.env)
│   ├── db.py                      # Async SQLAlchemy engine & session factory
│   ├── enums.py                   # QuestionDifficulty and QuestionType enums
│   ├── models.py                  # Book, Chapter, Question ORM models
│   ├── schemas.py                 # Request/response Pydantic schemas
│   ├── prompts/
│   │   ├── loader.py              # Cached Markdown prompt loader
│   │   └── tutor.md               # Bulk question-generation system prompt
│   ├── routers/
│   │   ├── books.py               # /books endpoints
│   │   ├── chapters.py            # /chapters endpoints
│   │   └── questions.py           # /questions/generate and /questions/ endpoints
│   └── services/
│       ├── books_service.py       # Book listing & PDF chapter persistence
│       ├── chapters_service.py    # Chapter listing & text retrieval
│       ├── chat_agent.py          # Gemini model & structured agent setup
│       ├── pdf_parser.py          # PDF validation, TOC extraction, text cleaner
│       └── questions_service.py   # Question generation, persistence, and filtering
├── static/
│   ├── index.html                 # Question Bank, Upload Textbook, & Reader markup
│   ├── styles.css                 # Light/dark theme, custom loaders, responsive layout
│   └── app.js                     # Client state, parallel upload generation, summaries
└── tests/                         # Unit, service, FastAPI route, & frontend tests
```

## 🔧 Development

Run the test suite with `unittest` (no extra test packages required; PostgreSQL and Gemini calls are isolated in unit/route tests):

```powershell
# Run all tests (40 tests)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Verify Python syntax and SQLAlchemy ORM mappers
.\.venv\Scripts\python.exe -m py_compile main.py app/config.py app/db.py app/enums.py app/models.py app/schemas.py app/routers/books.py app/routers/chapters.py app/routers/questions.py app/services/books_service.py app/services/chapters_service.py app/services/chat_agent.py app/services/pdf_parser.py app/services/questions_service.py
.\.venv\Scripts\python.exe -c "from sqlalchemy.orm import configure_mappers; import main, app.models; configure_mappers()"

# Verify frontend JavaScript syntax (requires Node.js)
node --check static/app.js
```

## 📜 License

Copyright 2026 Disha Learning.

Licensed under the **[PolyForm Noncommercial License 1.0.0](LICENSE)** (`PolyForm-Noncommercial-1.0.0`).

- **Permitted:** Personal, non-commercial use, study, experimentation, and other uses permitted under the [license terms](LICENSE).
- **Restricted:** Commercial use by companies or businesses is **not permitted** without a separate commercial license or written permission from Disha Learning.

