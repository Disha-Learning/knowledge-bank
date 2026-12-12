from typing import Annotated

from fastapi import APIRouter, Query

from app.schemas import (
    GenerateQuestionsRequest,
    GenerateQuestionsResponse,
    GetQuestionsRequest,
    GlobalResponse,
    QuestionOut,
)
from app.services import questions_service

router = APIRouter(prefix="/questions")


@router.get("/")
async def get_questions(
    params: Annotated[GetQuestionsRequest, Query()],
) -> GlobalResponse[list[QuestionOut]]:
    return await questions_service.get_questions(params)


@router.post("/generate")
async def generate(req: GenerateQuestionsRequest) -> GlobalResponse[GenerateQuestionsResponse]:
    return await questions_service.generate(req)
