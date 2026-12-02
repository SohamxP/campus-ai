from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.auth.authorization import require_course_owner
from app.auth.dependencies import get_current_user_id
from app.db.retrieval_repository import (
    retrieve_hybrid_chunks,
    retrieve_reranked_chunks,
    retrieve_vector_chunks,
)
from app.services.embedding_service import create_embedding
from app.services.query_embedding_cache import query_cache
from app.services.generation_service import generate_grounded_answer
from app.core_config import settings

router = APIRouter(prefix="/query", tags=["query"])


class RetrievalRequest(BaseModel):
    course_id: UUID
    question: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=5, ge=1, le=10)


def authorize_query(
    request: RetrievalRequest,
    user_id: str,
):
    require_course_owner(
        str(request.course_id),
        user_id,
    )


@router.post("/retrieve")
def retrieve(
    request: RetrievalRequest,
    user_id: str = Depends(get_current_user_id),
):
    authorize_query(request, user_id)

    query_embedding = query_cache.get(user_id, str(request.course_id), request.question, create_embedding)

    chunks = retrieve_vector_chunks(
        course_id=str(request.course_id),
        query_embedding=query_embedding,
        limit=request.limit,
    )

    return {
        "retrieval_type": "vector",
        "question": request.question,
        "results": chunks,
    }


@router.post("/retrieve-hybrid")
def retrieve_hybrid(
    request: RetrievalRequest,
    user_id: str = Depends(get_current_user_id),
):
    authorize_query(request, user_id)

    query_embedding = query_cache.get(user_id, str(request.course_id), request.question, create_embedding)

    chunks = retrieve_hybrid_chunks(
        course_id=str(request.course_id),
        question=request.question,
        query_embedding=query_embedding,
        limit=request.limit,
    )

    return {
        "retrieval_type": "hybrid",
        "question": request.question,
        "results": chunks,
    }


@router.post("/retrieve-reranked")
def retrieve_reranked(
    request: RetrievalRequest,
    user_id: str = Depends(get_current_user_id),
):
    authorize_query(request, user_id)

    query_embedding = query_cache.get(user_id, str(request.course_id), request.question, create_embedding)

    chunks = retrieve_reranked_chunks(
        course_id=str(request.course_id),
        question=request.question,
        query_embedding=query_embedding,
        limit=request.limit,
    )

    return {
        "retrieval_type": "hybrid_reranked",
        "question": request.question,
        "results": chunks,
    }


@router.post("/answer")
def answer(
    request: RetrievalRequest,
    user_id: str = Depends(get_current_user_id),
):
    authorize_query(request, user_id)

    query_embedding = query_cache.get(user_id, str(request.course_id), request.question, create_embedding)

    if settings.enable_reranker:
        chunks = retrieve_reranked_chunks(
            course_id=str(request.course_id),
            question=request.question,
            query_embedding=query_embedding,
            limit=request.limit,
        )
    else:
        chunks = retrieve_hybrid_chunks(
            course_id=str(request.course_id),
            question=request.question,
            query_embedding=query_embedding,
            limit=request.limit,
        )

    if not chunks:
        return {
            "question": request.question,
            "answer": "I could not find relevant course material for this question.",
            "sources": [],
        }

    generated_answer = generate_grounded_answer(
        question=request.question,
        chunks=chunks,
        user_id=user_id,
    )

    sources = [
        {
            "chunk_id": chunk["chunk_id"],
            "document_id": chunk["document_id"],
            "filename": chunk["filename"],
            "page_number": chunk["page_number"],
            "rrf_score": round(
                chunk.get("rrf_score", 0.0),
                6,
            ),
            "reranker_score": (
                round(
                    chunk["reranker_score"],
                    6,
                )
                if "reranker_score" in chunk
                else None
            ),
        }
        for chunk in chunks
    ]

    return {
        "question": request.question,
        "answer": generated_answer,
        "sources": sources,
    }
