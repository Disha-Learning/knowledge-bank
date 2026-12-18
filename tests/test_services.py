import io
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException, UploadFile

from app.enums import QuestionDifficulty, QuestionType
from app.models import Book, Chapter, Question as QuestionModel
from app.schemas import (
    GenerateQuestionsRequest,
    GetBooksRequest,
    GetQuestionsRequest,
    IngestBookRequest,
    Question,
    QuestionSet,
)
from app.services import books_service, chapters_service, questions_service


class _FakeScalarsResult:
    def __init__(self, items):
        self._items = items

    def all(self):
        return list(self._items)


class _FakeTransaction:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.session.committed = exc_type is None


class FakeAsyncSession:
    def __init__(self, *, scalar_value=None, scalars_items=None):
        self.scalar_value = scalar_value
        self.scalars_items = scalars_items or []
        self.added = []
        self.added_all = []
        self.statements = []
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def begin(self):
        return _FakeTransaction(self)

    def add(self, obj):
        self.added.append(obj)

    def add_all(self, objs):
        self.added_all.extend(objs)

    async def scalar(self, stmt):
        self.statements.append(stmt)
        return self.scalar_value

    async def scalars(self, stmt):
        self.statements.append(stmt)
        return _FakeScalarsResult(self.scalars_items)


class ExtractTokenUsageTests(unittest.TestCase):
    def test_extracts_and_sums_usage_metadata_including_cached_tokens(self):
        messages = [
            SimpleNamespace(content="no usage"),
            SimpleNamespace(
                usage_metadata={
                    "input_tokens": 1000,
                    "output_tokens": 250,
                    "total_tokens": 1250,
                    "input_token_details": {"cache_read": 400},
                }
            ),
            SimpleNamespace(
                usage_metadata={
                    "input_tokens": 500,
                    "output_tokens": 100,
                    "total_tokens": 600,
                }
            ),
        ]
        self.assertEqual(
            questions_service._extract_token_usage(messages),
            (1500, 350, 400, 1850),
        )

    def test_returns_none_tuple_when_no_usage_metadata_found(self):
        self.assertEqual(
            questions_service._extract_token_usage([SimpleNamespace(usage_metadata=None)]),
            (None, None, None, None),
        )


class BooksServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_ingest_book_persists_book_chapters_and_strips_nul_bytes(self):
        session = FakeAsyncSession()
        pdf_upload = UploadFile(filename="science.pdf", file=io.BytesIO(b"%PDF-1.4\n..."))
        fake_doc = MagicMock()
        fake_doc.__len__.return_value = 4
        toc = [("Ch 1", 0)]
        book_map = [("Ch\x00 1", "Water boils at $100^{\\circ}\\text{C}$\x00.")]

        with (
            patch("app.services.books_service.pymupdf.open", return_value=fake_doc),
            patch("app.services.books_service.validate_pdf") as mock_validate,
            patch(
                "app.services.books_service.parse_pdf_with_ai",
                new=AsyncMock(return_value=(toc, book_map)),
            ) as mock_parse,
            patch("app.services.books_service.AsyncSessionLocal", return_value=session),
        ):
            res = await books_service.ingest_book(
                pdf_upload,
                IngestBookRequest(name="Science 8", subject="Science", grade=8),
            )

        self.assertEqual(mock_validate.call_count, 2)
        mock_parse.assert_awaited_once()
        fake_doc.close.assert_called_once()
        self.assertTrue(res.success)
        self.assertEqual(res.data, toc)
        self.assertTrue(session.committed)
        self.assertEqual(len(session.added), 2)
        book_row, chapter_row = session.added
        self.assertIsInstance(book_row, Book)
        self.assertEqual((book_row.name, book_row.subject, book_row.grade), ("Science 8", "Science", 8))
        self.assertIsInstance(chapter_row, Chapter)
        self.assertEqual(chapter_row.name, "Ch 1")
        self.assertEqual(chapter_row.content, "Water boils at $100^{\\circ}\\text{C}$.")

    async def test_get_books_applies_filters_and_pagination(self):
        books = [Book(id=2, name="Science", subject="Science", grade=8)]
        session = FakeAsyncSession(scalars_items=books)

        with patch("app.services.books_service.AsyncSessionLocal", return_value=session):
            res = await books_service.get_books(
                GetBooksRequest(page=2, size=5, subject="Science", grade=8)
            )

        self.assertEqual(res.data, books)
        sql = str(session.statements[0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn("books.subject = 'Science'", sql)
        self.assertIn("books.grade = 8", sql)
        self.assertIn("LIMIT 5 OFFSET 5", sql)


class ChaptersServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_chapters_filters_by_book_id_and_orders_asc(self):
        chps = [Chapter(id=1, name="Light", content="...", book_id=1)]
        session = FakeAsyncSession(scalars_items=chps)
        with patch("app.services.chapters_service.AsyncSessionLocal", return_value=session):
            res = await chapters_service.get_chapters(1)
        self.assertEqual(res.data, chps)
        sql = str(session.statements[0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn("chapters.book_id = 1", sql)
        self.assertIn("ORDER BY chapters.id ASC", sql)

    async def test_get_chapter_text_returns_empty_string_when_missing(self):
        session = FakeAsyncSession(scalar_value=None)
        with patch("app.services.chapters_service.AsyncSessionLocal", return_value=session):
            text = await chapters_service.get_chapter_text(99)
        self.assertEqual(text, "")


class QuestionsServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_generate_raises_404_when_chapter_text_is_empty(self):
        with (
            patch("app.services.questions_service.chapters_service.get_chapter_text", new=AsyncMock(return_value="   ")),
            patch("app.services.questions_service.chat_agent.agent") as mock_agent,
        ):
            with self.assertRaises(HTTPException) as ctx:
                await questions_service.generate(GenerateQuestionsRequest(chapter_id=10))
        self.assertEqual(ctx.exception.status_code, 404)
        mock_agent.ainvoke.assert_not_called()

    async def test_generate_wraps_ai_errors_as_502(self):
        mock_agent = SimpleNamespace(ainvoke=AsyncMock(side_effect=RuntimeError("quota exceeded")))
        with (
            patch("app.services.questions_service.chapters_service.get_chapter_text", new=AsyncMock(return_value="Light text")),
            patch("app.services.questions_service.chat_agent.agent", mock_agent),
        ):
            with self.assertRaises(HTTPException) as ctx:
                await questions_service.generate(GenerateQuestionsRequest(chapter_id=10))
        self.assertEqual(ctx.exception.status_code, 502)
        self.assertIn("quota exceeded", ctx.exception.detail)

    async def test_generate_raises_502_when_structured_response_missing(self):
        mock_agent = SimpleNamespace(ainvoke=AsyncMock(return_value={"messages": [], "structured_response": None}))
        with (
            patch("app.services.questions_service.chapters_service.get_chapter_text", new=AsyncMock(return_value="Light text")),
            patch("app.services.questions_service.chat_agent.agent", mock_agent),
        ):
            with self.assertRaises(HTTPException) as ctx:
                await questions_service.generate(GenerateQuestionsRequest(chapter_id=10))
        self.assertEqual(ctx.exception.status_code, 502)

    async def test_generate_sanitizes_nul_bytes_persists_questions_and_returns_metrics(self):
        q1 = Question(
            difficulty=QuestionDifficulty.EASY,
            type=QuestionType.MCQ,
            question="At what temperature does acetone boil?\nA. 56 \x00\x00C\nB. 78 \x00\x00C\nC. 100 C\nD. 61 C",
            answer="A. 56 \x00\x00C",
        )
        ai_result = {
            "messages": [
                SimpleNamespace(
                    usage_metadata={
                        "input_tokens": 900,
                        "output_tokens": 150,
                        "total_tokens": 1050,
                        "input_token_details": {"cache_read": 200},
                    }
                )
            ],
            "structured_response": QuestionSet(questions=[q1]),
        }
        mock_agent = SimpleNamespace(ainvoke=AsyncMock(return_value=ai_result))
        session = FakeAsyncSession()

        with (
            patch("app.services.questions_service.chapters_service.get_chapter_text", new=AsyncMock(return_value="Acetone boils at 56 C.")),
            patch("app.services.questions_service.chat_agent.agent", mock_agent),
            patch("app.services.questions_service.AsyncSessionLocal", return_value=session),
        ):
            res = await questions_service.generate(GenerateQuestionsRequest(chapter_id=40))

        self.assertTrue(res.success)
        self.assertEqual(len(res.data.questions), 1)
        self.assertNotIn("\x00", res.data.questions[0].question)
        self.assertNotIn("\x00", res.data.questions[0].answer)
        self.assertEqual(res.data.input_tokens, 900)
        self.assertEqual(res.data.output_tokens, 150)
        self.assertEqual(res.data.cached_tokens, 200)
        self.assertEqual(res.data.total_tokens, 1050)
        self.assertGreaterEqual(res.data.response_time_ms, 0)

        self.assertTrue(session.committed)
        self.assertEqual(len(session.added_all), 1)
        saved: QuestionModel = session.added_all[0]
        self.assertEqual(saved.chapter_id, 40)
        self.assertNotIn("\x00", saved.question)
        self.assertNotIn("\x00", saved.answer)

        invoked_payload = mock_agent.ainvoke.await_args.args[0]
        self.assertIn("<chapter>\nAcetone boils at 56 C.\n</chapter>", invoked_payload["messages"][0]["content"])

    async def test_get_questions_applies_book_chapter_difficulty_type_and_pagination(self):
        items = [
            QuestionModel(
                id=5,
                chapter_id=40,
                difficulty=QuestionDifficulty.HARD,
                type=QuestionType.LONG_ANSWER,
                question="Explain distillation.",
                answer="Distillation separates miscible liquids.",
            )
        ]
        session = FakeAsyncSession(scalars_items=items)

        with patch("app.services.questions_service.AsyncSessionLocal", return_value=session):
            res = await questions_service.get_questions(
                GetQuestionsRequest(
                    page=3,
                    size=10,
                    book_id=2,
                    chapter_id=40,
                    difficulty=QuestionDifficulty.HARD,
                    type=QuestionType.LONG_ANSWER,
                )
            )

        self.assertEqual(res.data, items)
        sql = str(session.statements[0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn("JOIN chapters", sql)
        self.assertIn("chapters.book_id = 2", sql)
        self.assertIn("questions.chapter_id = 40", sql)
        self.assertIn("questions.difficulty = 'hard'", sql)
        self.assertIn("questions.type = 'long_answer'", sql)
        self.assertIn("LIMIT 10 OFFSET 20", sql)


if __name__ == "__main__":
    unittest.main()
