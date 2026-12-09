from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict

### base 

T = TypeVar("T")


class GlobalResponse(BaseModel, Generic[T]):
    success: bool = True
    data: T | None = None
    error: Any = None
    trace_id: str | None = None
    


### books

class GetBooksRequest(BaseModel):
    page: int = 1
    size: int = 10
    subject: str | None = None
    grade: int | None = None
    
class BookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    name: str
    subject: str | None = None
    grade: int | None = None
    
    
class IngestBookRequest(BaseModel):
    name: str
    subject: str | None = None
    grade: int | None = None
    
    
### chapters

class GetChaptersRequest(BaseModel):
    book_id: int | None = None
    
class ChapterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    
    id: int
    name: str
    
### questions

class AskAIRequest(BaseModel):
    input: str
    session_id: str
    chapter_id: int

class AskAIResponse(BaseModel):
    answer: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None
    total_tokens: int | None = None
    response_time_ms: int
    
class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    
    text: str