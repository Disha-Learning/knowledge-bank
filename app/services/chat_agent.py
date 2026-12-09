
from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import InMemorySaver

from app.config import settings
from app.prompts.loader import load_prompt

model = init_chat_model("google_genai:gemini-3.5-flash-lite", api_key=settings.GEMINI_API_KEY)


agent = create_agent(
    model=model,
    system_prompt= load_prompt("tutor"),
    checkpointer=InMemorySaver(),
)