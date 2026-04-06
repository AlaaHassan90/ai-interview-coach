import uuid
from typing import Dict, Any, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from pydantic import BaseModel

from schemas import (
    StartSessionRequest,
    StartSessionResponse,
    AnswerRequest,
    AnswerResponse,
    Question,
    Evaluation,
    AnswerAPIResponse,          # ✅ union: AnswerResponse | FinalSessionResponse
    FinalSessionResponse,       # ✅ for type clarity (optional)
)
from llm import generate_json, LLMError

load_dotenv()

MAX_QUESTIONS = 10

app = FastAPI(title="AI Interview Coach (Ollama)")
app.mount("/static", StaticFiles(directory="static"), name="static")

# In-memory sessions (MVP)
SESSIONS: Dict[str, Dict[str, Any]] = {}


@app.get("/")
def root():
    return FileResponse("static/index.html")


def build_question_task(job_title: str, level: str, previous_questions: List[str]) -> str:
    prev = "\n".join([f"- {q}" for q in previous_questions[-8:]]) if previous_questions else "None"

    return f"""
You are an interview coach. Generate ONE interview question for:

Job title: {job_title}
Level: {level}

Hard rules:
- Do NOT repeat any previous question.
- Keep it realistic and commonly asked.
- Write in Arabic or English based on the job title language (if job title is English -> English; otherwise Arabic).
- Provide:
  - question (string)
  - category: one of ["behavioral","technical","case","system_design","hr"]
  - difficulty: one of ["easy","medium","hard"]
  - must_cover: 3 to 7 bullet strings

Previous questions to avoid:
{prev}

Return JSON with EXACT keys:
{{
  "question": "...",
  "category": "...",
  "difficulty": "...",
  "must_cover": ["...", "...", "..."]
}}
""".strip()


def build_eval_task(job_title: str, level: str, question: Question, user_answer: str) -> str:
    # Keep prompt small for speed
    return f"""
Evaluate the interview answer.

Question: {question.question}
Answer:
{user_answer}

Return ONLY JSON:
{{
  "question": "{question.question}",
  "user_answer": "...",
  "score": 0-10,
  "rubric_breakdown": {{
    "clarity": 0-2,
    "structure": 0-2,
    "relevance": 0-2,
    "depth": 0-2,
    "examples": 0-2
  }},
  "strengths": ["...", "..."],
  "improvements": ["...", "...", "..."]
}}

Rules (must follow):
- strengths must contain at least 2 items
- improvements must contain at least 3 items
- score MUST equal sum of rubric_breakdown
""".strip()


def _normalize_evaluation_json(ev_json: Dict[str, Any], question_text: str, user_answer: str) -> Dict[str, Any]:
    """
    Guardrails for open-source models:
    - ensures required keys exist
    - ensures lists have minimum lengths
    - ensures rubric keys exist and are ints
    - ensures score equals rubric sum
    """
    ev_json = dict(ev_json or {})

    ev_json["question"] = str(ev_json.get("question") or question_text)
    ev_json["user_answer"] = str(ev_json.get("user_answer") or user_answer)

    # strengths / improvements
    strengths = ev_json.get("strengths") or []
    improvements = ev_json.get("improvements") or []

    if not isinstance(strengths, list):
        strengths = [str(strengths)]
    if not isinstance(improvements, list):
        improvements = [str(improvements)]

    while len(strengths) < 2:
        strengths.append("Your answer is clear and relevant.")
    while len(improvements) < 3:
        improvements.append("Add a specific example or metric to strengthen the answer.")

    ev_json["strengths"] = strengths[:5]
    ev_json["improvements"] = improvements[:7]

    # rubric
    rb = ev_json.get("rubric_breakdown") or {}
    if not isinstance(rb, dict):
        rb = {}

    required = ["clarity", "structure", "relevance", "depth", "examples"]
    clean_rb: Dict[str, int] = {}
    for k in required:
        v = rb.get(k, 1)
        try:
            iv = int(v)
        except Exception:
            iv = 1
        clean_rb[k] = max(0, min(2, iv))

    ev_json["rubric_breakdown"] = clean_rb

    # score consistency
    computed = sum(clean_rb[k] for k in required)
    try:
        score = int(ev_json.get("score", computed))
    except Exception:
        score = computed
    if score != computed:
        score = computed
    ev_json["score"] = max(0, min(10, score))

    return ev_json


@app.post("/api/start", response_model=StartSessionResponse)
def start_session(req: StartSessionRequest):
    session_id = str(uuid.uuid4())
    SESSIONS[session_id] = {
        "job_title": req.job_title,
        "level": req.level,
        "questions": [],          # list of question strings
        "history": [],            # list of {question, answer, evaluation}
        "last_question_obj": None,
    }

    try:
        task = build_question_task(req.job_title, req.level, [])
        q_json = generate_json(task, temperature=0.6)
        question = Question(**q_json)
    except (LLMError, Exception) as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate first question: {e}")

    SESSIONS[session_id]["questions"].append(question.question)
    SESSIONS[session_id]["last_question_obj"] = question

    return StartSessionResponse(session_id=session_id, first_question=question)


@app.post("/api/answer", response_model=AnswerAPIResponse)
def answer(req: AnswerRequest):
    s = SESSIONS.get(req.session_id)
    if not s:
        raise HTTPException(status_code=404, detail="Session not found")

    last_q: Optional[Question] = s.get("last_question_obj")
    if last_q is None:
        raise HTTPException(status_code=400, detail="No active question. Start a new session.")

    # 1) Evaluate
    try:
        task = build_eval_task(s["job_title"], s["level"], last_q, req.user_answer)
        raw_ev_json = generate_json(task, temperature=0.0)
        ev_json = _normalize_evaluation_json(raw_ev_json, last_q.question, req.user_answer)
        evaluation = Evaluation(**ev_json)
    except (LLMError, Exception) as e:
        raise HTTPException(status_code=500, detail=f"Failed to evaluate answer: {e}")

    s["history"].append(
        {
            "question": last_q.model_dump(),
            "answer": req.user_answer,
            "evaluation": evaluation.model_dump(),
        }
    )

    # ✅ After saving evaluation, determine if we just completed the final question.
    # s["questions"] holds the number of questions asked so far.
    if len(s["questions"]) >= MAX_QUESTIONS:
        # Compute final score (average of 10 evaluations)
        total_score = sum(item["evaluation"]["score"] for item in s["history"])
        average_score = round(total_score / MAX_QUESTIONS, 2)

        rubric_totals = {k: 0 for k in ["clarity", "structure", "relevance", "depth", "examples"]}
        for item in s["history"]:
            rb = item["evaluation"]["rubric_breakdown"]
            for k in rubric_totals:
                rubric_totals[k] += int(rb.get(k, 0))

        rubric_avg = {k: round(v / MAX_QUESTIONS, 2) for k, v in rubric_totals.items()}

        return FinalSessionResponse(
            final_session=True,
            average_score=average_score,
            rubric_average=rubric_avg,
            total_questions=MAX_QUESTIONS,
        )

    # 2) Generate next question
    try:
        task2 = build_question_task(s["job_title"], s["level"], s["questions"])
        nq_json = generate_json(task2, temperature=0.7)
        next_question = Question(**nq_json)
    except (LLMError, Exception) as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate next question: {e}")

    s["questions"].append(next_question.question)
    s["last_question_obj"] = next_question

    return AnswerResponse(evaluation=evaluation, next_question=next_question)


class BetterAnswerRequest(BaseModel):
    question: str
    user_answer: str


@app.post("/api/better-answer")
def generate_better_answer(req: BetterAnswerRequest):
    prompt = f"""
Improve this interview answer.

Question:
{req.question}

Original Answer:
{req.user_answer}

Write a stronger version (5-7 lines max).
Do not add explanations.
Return only the improved answer text.
""".strip()

    try:
        improved = generate_json(
            f'Return JSON: {{"better_answer": "text"}}\n\n{prompt}',
            temperature=0.0,
        )
        # Ensure key exists
        if not isinstance(improved, dict) or "better_answer" not in improved:
            return {"better_answer": ""}
        return {"better_answer": str(improved["better_answer"])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/session/{session_id}")
def get_session(session_id: str):
    s = SESSIONS.get(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="Session not found")
    return {
        "job_title": s["job_title"],
        "level": s["level"],
        "questions_count": len(s["questions"]),
        "history": s["history"],
    }