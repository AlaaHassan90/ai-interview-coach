from pydantic import BaseModel, Field
from typing import Literal, List, Optional, Dict


class StartSessionRequest(BaseModel):
    job_title: str = Field(..., min_length=2, max_length=80)
    level: Literal["junior", "mid", "senior"] = "junior"


class Question(BaseModel):
    question: str = Field(..., min_length=5)
    category: Literal["behavioral", "technical", "case", "system_design", "hr"]
    difficulty: Literal["easy", "medium", "hard"]
    must_cover: List[str] = Field(..., min_items=3, max_items=7) # type: ignore


class Evaluation(BaseModel):
    question: str
    user_answer: str
    score: int
    rubric_breakdown: Dict[str, int]
    strengths: List[str]
    improvements: List[str]


class StartSessionResponse(BaseModel):
    session_id: str
    first_question: Question


class AnswerRequest(BaseModel):
    session_id: str
    user_answer: str = Field(..., min_length=1, max_length=6000)


class AnswerResponse(BaseModel):
    evaluation: Evaluation
    next_question: Question

from typing import Union, Dict

class FinalSessionResponse(BaseModel):
    final_session: bool = True
    average_score: float
    rubric_average: Dict[str, float]
    total_questions: int

# ده اللي endpoint هيرجعه
AnswerAPIResponse = Union[AnswerResponse, FinalSessionResponse]