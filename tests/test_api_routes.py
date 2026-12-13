import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException

import main
from app.enums import QuestionDifficulty, QuestionType
from app.schemas import (
    BookOut,
    ChapterOut,
    GenerateQuestionsResponse,
    GlobalResponse,
    Question,
    QuestionOut,
)


class ApiRoutesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        transport = httpx.ASGITransport(app=main.app)
        self.client = httpx.AsyncClient(transport=transport, base_url="http://testserver")

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_root_and_static_assets_return_200_with_no_store_header(self):
        for path, ctype in [
            ("/", "text/html"),
            ("/static/styles.css", "text/css"),
            ("/static/app.js", "javascript"),
        ]:
            res = await self.client.get(path)
            self.assertEqual(res.status_code, 200, path)
            self.assertEqual(res.headers.get("cache-control"), "no-store")
            self.assertIn(ctype, res.headers.get("content-type", ""))

    async def test_get_books_passes_query_params_and_returns_global_response(self):
        sample = [BookOut(id=1, name="Science", subject="Physics", grade=8)]
        mock_get = AsyncMock(return_value=GlobalResponse(data=sample))
        with patch("app.routers.books.books_service.get_books", mock_get):
            res = await self.client.get("/books/?page=2&size=5&subject=Physics&grade=8")

        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"], [{"id": 1, "name": "Science", "subject": "Physics", "grade": 8}])
        called_params = mock_get.await_args.args[0]
        self.assertEqual((called_params.page, called_params.size, called_params.subject, called_params.grade), (2, 5, "Physics", 8))

    async def test_post_books_ingest_parses_multipart_and_validates_required_fields(self):
        mock_ingest = AsyncMock(return_value=GlobalResponse(data=[("Ch 1", 0), ("Ch 2", 4)]))
        with patch("app.routers.books.books_service.ingest_book", mock_ingest):
            res = await self.client.post(
                "/books/ingest",
                files={"file": ("science.pdf", b"%PDF-1.4...", "application/pdf")},
                data={"name": "Science 8", "subject": "Science", "grade": "8"},
            )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["data"], [["Ch 1", 0], ["Ch 2", 4]])

        missing_name = await self.client.post(
            "/books/ingest",
            files={"file": ("science.pdf", b"%PDF-1.4...", "application/pdf")},
        )
        self.assertEqual(missing_name.status_code, 422)

    async def test_chapters_endpoints_return_chapters_and_content(self):
        mock_chps = AsyncMock(return_value=GlobalResponse(data=[ChapterOut(id=3, name="Light")]))
        mock_content = AsyncMock(return_value=GlobalResponse(data="Light reflects cleanly."))

        with (
            patch("app.routers.chapters.chapters_service.get_chapters", mock_chps),
            patch("app.routers.chapters.chapters_service.get_chapter", mock_content),
        ):
            r_list = await self.client.get("/chapters/?book_id=9")
            r_text = await self.client.get("/chapters/content/3")

        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(r_list.json()["data"], [{"id": 3, "name": "Light"}])
        mock_chps.assert_awaited_once_with(9)

        self.assertEqual(r_text.status_code, 200)
        self.assertEqual(r_text.json()["data"], "Light reflects cleanly.")
        mock_content.assert_awaited_once_with(3)

    async def test_get_questions_filters_and_rejects_invalid_enum(self):
        q_out = [
            QuestionOut(
                id=11,
                chapter_id=3,
                difficulty=QuestionDifficulty.EASY,
                type=QuestionType.MCQ,
                question="Q?\nA. 1\nB. 2\nC. 3\nD. 4",
                answer="A. 1",
            )
        ]
        mock_get = AsyncMock(return_value=GlobalResponse(data=q_out))
        with patch("app.routers.questions.questions_service.get_questions", mock_get):
            res = await self.client.get("/questions/?page=1&size=20&book_id=1&chapter_id=3&difficulty=easy&type=mcq")

        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()["data"]), 1)

        bad_enum = await self.client.get("/questions/?difficulty=extreme")
        self.assertEqual(bad_enum.status_code, 422)

    async def test_post_questions_generate_returns_metrics_and_propagates_errors(self):
        gen_resp = GenerateQuestionsResponse(
            questions=[
                Question(
                    difficulty=QuestionDifficulty.MEDIUM,
                    type=QuestionType.SHORT_ANSWER,
                    question="Why does light bend?",
                    answer="Change in speed across media.",
                )
            ],
            input_tokens=800,
            output_tokens=120,
            cached_tokens=0,
            total_tokens=920,
            response_time_ms=650,
        )
        with patch(
            "app.routers.questions.questions_service.generate",
            new=AsyncMock(return_value=GlobalResponse(data=gen_resp)),
        ):
            res = await self.client.post("/questions/generate", json={"chapter_id": 3})

        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        self.assertEqual(data["total_tokens"], 920)
        self.assertEqual(len(data["questions"]), 1)

        with patch(
            "app.routers.questions.questions_service.generate",
            new=AsyncMock(side_effect=HTTPException(status_code=404, detail="No readable content")),
        ):
            err_res = await self.client.post("/questions/generate", json={"chapter_id": 999})
        self.assertEqual(err_res.status_code, 404)

        bad_body = await self.client.post("/questions/generate", json={})
        self.assertEqual(bad_body.status_code, 422)

    async def test_post_questions_export_pdf_validates_payload_and_calls_generator(self):
        payload = {
            "title": "AC & EMI Test",
            "grade": 12,
            "subject": "Physics",
            "questions": [
                {
                    "type": "mcq",
                    "question": "Unit of flux?\nA. Weber\nB. Tesla",
                    "answer": "A. Weber",
                }
            ],
        }
        with patch("app.routers.questions.pdf_generator.generate_pdf_for_test", return_value=b"%PDF-1.7-mock") as mock_pdf:
            res = await self.client.post("/questions/export-pdf", json=payload)

        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["success"])
        called_req = mock_pdf.call_args.args[0]
        self.assertEqual(called_req.title, "AC & EMI Test")
        self.assertEqual(called_req.questions[0].type, QuestionType.MCQ)

        bad_type = await self.client.post(
            "/questions/export-pdf",
            json={
                "title": "Bad",
                "questions": [{"type": "essay", "question": "Q", "answer": "A"}],
            },
        )
        self.assertEqual(bad_type.status_code, 422)


if __name__ == "__main__":
    unittest.main()
