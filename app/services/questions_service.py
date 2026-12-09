import logging
import time

from fastapi import HTTPException, status

from app.schemas import AskAIRequest, AskAIResponse, GlobalResponse
from app.services import chapters_service, chat_agent

logger = logging.getLogger(__name__)

# Tracks the last chapter injected per in-memory LangGraph session so we only
# resend <chapter> text on the first turn or when the user switches chapters.
_session_chapters: dict[str, int] = {}


def _extract_message_text(message: object) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        return "".join(parts)
    return str(content)


def _extract_token_usage(
    messages: list[object],
) -> tuple[int | None, int | None, int | None, int | None]:
    input_total = 0
    output_total = 0
    cached_total = 0
    grand_total = 0
    found = False

    for msg in messages:
        usage = getattr(msg, "usage_metadata", None)
        if not isinstance(usage, dict):
            continue
        found = True
        input_total += int(usage.get("input_tokens") or 0)
        output_total += int(usage.get("output_tokens") or 0)
        grand_total += int(usage.get("total_tokens") or 0)
        input_details = usage.get("input_token_details")
        if isinstance(input_details, dict):
            cached_total += int(input_details.get("cache_read") or 0)

    if not found:
        return None, None, None, None
    return input_total, output_total, cached_total, grand_total


async def ask(req: AskAIRequest) -> GlobalResponse[AskAIResponse]:
    """Send a user turn to the tutor agent and return reply with usage metrics."""
    started_at = time.perf_counter()
    prompt = req.input.strip()
    if not prompt:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Prompt cannot be empty.")

    config = {"configurable": {"thread_id": req.session_id}}
    snapshot = await chat_agent.agent.aget_state(config)
    existing_messages = snapshot.values.get("messages", []) if snapshot else []
    prev_count = len(existing_messages)
    needs_chapter = prev_count == 0 or _session_chapters.get(req.session_id) != req.chapter_id

    if needs_chapter:
        chapter_text = await chapters_service.get_chapter_text(req.chapter_id)
        if not chapter_text.strip():
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"No readable content found for chapter {req.chapter_id}.",
            )
        user_content = f"<chapter>\n{chapter_text}\n</chapter>\n\n{prompt}"
    else:
        user_content = prompt

    try:
        result = await chat_agent.agent.ainvoke(
            {"messages": [{"role": "user", "content": user_content}]},
            config=config,
        )
    except Exception as exc:
        logger.exception("AI agent invocation failed for session %s", req.session_id)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            f"AI request failed: {exc}",
        ) from exc

    _session_chapters[req.session_id] = req.chapter_id
    all_messages = result.get("messages") or []
    turn_messages = all_messages[prev_count:] if len(all_messages) > prev_count else all_messages[-1:]
    reply = _extract_message_text(all_messages[-1]) if all_messages else ""
    input_tokens, output_tokens, cached_tokens, total_tokens = _extract_token_usage(turn_messages)
    elapsed_ms = round((time.perf_counter() - started_at) * 1000)

    return GlobalResponse(
        data=AskAIResponse(
            answer=reply,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached_tokens,
            total_tokens=total_tokens,
            response_time_ms=elapsed_ms,
        )
    )
