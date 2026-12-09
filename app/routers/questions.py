from fastapi import APIRouter

from app.schemas import AskAIRequest, AskAIResponse, GlobalResponse
from app.services import questions_service

router = APIRouter(prefix="/questions")


@router.post("/ask")
async def ask(req: AskAIRequest) -> GlobalResponse[AskAIResponse]:
    return await questions_service.ask(req)
