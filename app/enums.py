from enum import Enum


class QuestionType(str, Enum):
    MCQ  = "mcq"
    SHORT_ANSWER = "short_answer"
    LONG_ANSWER = "long_answer"
    
class QuestionDifficulty(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ContentType(str, Enum):
    PDF = "application/pdf"
    PNG = "image/png"