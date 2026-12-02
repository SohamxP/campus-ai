from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth.authorization import require_course_owner
from app.auth.dependencies import get_current_user_id
from app.db.study_repository import (
    get_course_chunks,
    get_adaptive_history,
    get_topic_chunks,
    get_course_topics,
    get_mastery,
    get_quiz_question_course_id,
    list_flashcards,
    list_quiz_questions,
    save_flashcards,
    save_quiz_questions,
    submit_quiz_answer,
)
from app.services.study_service import (
    generate_flashcards,
    generate_quiz,
)
from app.services.topic_service import normalize_topics
from app.services.admission import ai_admission
from app.db.review_repository import review_available, due_cards, record_review, ReviewConflict
from app.services.adaptive_learning import profile_topics, allocate_questions, restrict_plan, meets_plan

router = APIRouter(tags=["study"])


class GenerateRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=15)


class AnswerRequest(BaseModel):
    selected_answer: str = Field(min_length=1)


@router.post("/courses/{course_id}/flashcards/generate")
def create_flashcards(
    course_id: UUID,
    request: GenerateRequest,
    user_id: str = Depends(get_current_user_id),
):
    require_course_owner(
        str(course_id),
        user_id,
    )

    with ai_admission.acquire(user_id):
        chunks = get_course_chunks(str(course_id), limit=30)

        if not chunks:
            raise HTTPException(
                status_code=400,
                detail="Course has no indexed material.",
            )

        flashcards = generate_flashcards(
            chunks,
            request.count,
            user_id,
        )

        saved = save_flashcards(
            str(course_id),
            flashcards,
        )

        return {
            "flashcards": saved,
        }


@router.get("/courses/{course_id}/flashcards")
def get_flashcards(
    course_id: UUID,
    user_id: str = Depends(get_current_user_id),
):
    require_course_owner(
        str(course_id),
        user_id,
    )

    return {
        "flashcards": list_flashcards(
            str(course_id)
        )
    }


@router.post("/courses/{course_id}/quiz/generate")
def create_quiz(
    course_id: UUID,
    request: GenerateRequest,
    user_id: str = Depends(get_current_user_id),
):
    require_course_owner(
        str(course_id),
        user_id,
    )

    with ai_admission.acquire(user_id):
        chunks = get_course_chunks(str(course_id), limit=30)

        if not chunks:
            raise HTTPException(
                status_code=400,
                detail="Course has no indexed material.",
            )

        questions = generate_quiz(
            chunks,
            request.count,
            user_id,
        )

        canonical_topics = get_course_topics(
            str(course_id)
        )

        normalized_topics = normalize_topics(
            [question["topic"] for question in questions],
            canonical_topics,
        )
        for question, topic in zip(questions, normalized_topics):
            question["topic"] = topic

        saved = save_quiz_questions(
            str(course_id),
            questions,
        )

        return {
            "questions": saved,
        }


@router.get("/courses/{course_id}/study-plan")
def study_plan(course_id: UUID, user_id: str = Depends(get_current_user_id)):
    require_course_owner(str(course_id), user_id)
    profiles = profile_topics(get_adaptive_history(str(course_id)))
    return {"topics": profiles, "next_quiz": allocate_questions(profiles, 5)}


@router.post("/courses/{course_id}/quiz/adaptive")
def create_adaptive_quiz(
    course_id: UUID,
    request: GenerateRequest,
    user_id: str = Depends(get_current_user_id),
):
    course = str(course_id)
    require_course_owner(course, user_id)
    with ai_admission.acquire(user_id):
        chunks = get_course_chunks(course, limit=30)
        if not chunks:
            raise HTTPException(400, "Course has no indexed material.")
        profiles = profile_topics(get_adaptive_history(course))
        plan = allocate_questions(profiles, request.count)
        targeted = get_topic_chunks(course, [item["topic"] for item in plan["focus"]])
        plan = restrict_plan(plan, set(targeted))
        # Up to 9 focused chunks, then general context; preserve unique content in the 12-chunk prompt.
        context = []
        seen = set()
        for chunk in [c for item in plan["focus"] for c in targeted[item["topic"]]] + chunks:
            key = (chunk["page_number"], chunk["content"])
            if key not in seen and len(chunk["content"].strip()) > 80:
                seen.add(key)
                context.append(chunk)
            if len(context) == 12:
                break
        questions = generate_quiz(context, request.count, user_id, plan=plan)
        canonical = [item["topic"] for item in plan["focus"]] + get_course_topics(course)
        normalized = normalize_topics([q["topic"] for q in questions], canonical)
        for question, topic in zip(questions, normalized):
            question["topic"] = topic
        if not meets_plan(questions, plan):
            raise HTTPException(502, "AI did not meet the adaptive topic plan. Nothing was saved.")
        saved = save_quiz_questions(course, questions)
        return {"questions": saved, "plan": plan, "personalized": bool(plan["focus"])}


@router.get("/courses/{course_id}/quiz")
def get_quiz(
    course_id: UUID,
    user_id: str = Depends(get_current_user_id),
):
    require_course_owner(
        str(course_id),
        user_id,
    )

    return {
        "questions": list_quiz_questions(
            str(course_id)
        )
    }


@router.post("/quiz/{question_id}/answer")
def answer_question(
    question_id: UUID,
    request: AnswerRequest,
    user_id: str = Depends(get_current_user_id),
):
    course_id = get_quiz_question_course_id(
        str(question_id)
    )

    if course_id is None:
        raise HTTPException(
            status_code=404,
            detail="Quiz question not found.",
        )

    require_course_owner(
        course_id,
        user_id,
    )

    try:
        result = submit_quiz_answer(
            str(question_id),
            request.selected_answer,
        )
    except ValueError:
        raise HTTPException(400, "Choose one of the available answer options.") from None

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Quiz question not found.",
        )

    return result


@router.get("/courses/{course_id}/mastery")
def mastery(
    course_id: UUID,
    user_id: str = Depends(get_current_user_id),
):
    require_course_owner(
        str(course_id),
        user_id,
    )

    return {
        "mastery": get_mastery(
            str(course_id)
        )
    }


class ReviewRequest(BaseModel):
    rating: Literal["again", "hard", "good", "easy"]
    expected_version: int = Field(ge=0)
    request_id: UUID


@router.get("/courses/{course_id}/flashcards/due")
def get_due_flashcards(course_id: UUID, user_id: str = Depends(get_current_user_id)):
    require_course_owner(str(course_id), user_id)
    if not review_available():
        raise HTTPException(503, "Spaced repetition is not configured yet.")
    return due_cards(str(course_id), user_id)


@router.post("/courses/{course_id}/flashcards/{card_id}/review")
def review_flashcard(course_id: UUID, card_id: UUID, request: ReviewRequest,
                     user_id: str = Depends(get_current_user_id)):
    require_course_owner(str(course_id), user_id)
    if not review_available():
        raise HTTPException(503, "Spaced repetition is not configured yet.")
    try:
        result = record_review(str(course_id), user_id, str(card_id), request.rating,
                               request.expected_version, str(request.request_id))
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from None
    if result is None:
        raise HTTPException(404, "Flashcard not found.")
    return result
