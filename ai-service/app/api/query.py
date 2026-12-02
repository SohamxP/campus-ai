from uuid import UUID
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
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
from app.services.conversation_service import ConversationTurn, build_context, select_saved_history, validate_citations
from app.db import conversation_repository as saved
from app.core_config import settings
from app.services.admission import ai_admission

router = APIRouter(prefix="/query", tags=["query"])


class RetrievalRequest(BaseModel):
    course_id: UUID
    question: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=5, ge=1, le=10)


class ConversationRequest(RetrievalRequest):
    history: list[ConversationTurn] = Field(default_factory=list, max_length=3)
    mode: Literal["auto", "standalone", "followup"] = "auto"
    conversation_id: UUID | None = None
    expected_revision: int | None = Field(default=None, ge=0, le=50)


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
    with ai_admission.acquire(user_id):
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
    with ai_admission.acquire(user_id):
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
    with ai_admission.acquire(user_id):
        query_embedding = query_cache.get(user_id, str(request.course_id), request.question, create_embedding)

        chunks = retrieve_reranked_chunks(
            course_id=str(request.course_id),
            question=request.question,
            query_embedding=query_embedding,
            limit=request.limit,
        )

        return {
            "retrieval_type": "hybrid_reranked" if all("reranker_score" in c for c in chunks) else "hybrid_fallback",
            "question": request.question,
            "results": chunks,
        }


def _answer(request, user_id, search_question, history=None):
    query_embedding = query_cache.get(user_id, str(request.course_id), search_question, create_embedding)
    retrieve_chunks = retrieve_reranked_chunks if settings.enable_reranker else retrieve_hybrid_chunks
    chunks = retrieve_chunks(
        course_id=str(request.course_id), question=search_question,
        query_embedding=query_embedding, limit=request.limit,
    )
    if not chunks:
        return {"question":request.question,
                "answer":"I could not find relevant course material for this question.", "sources":[]}
    kwargs = {"question":request.question,"chunks":chunks,"user_id":user_id}
    if history:
        kwargs["history"] = history
    generated_answer = generate_grounded_answer(**kwargs)
    sources = [{
        "chunk_id":chunk["chunk_id"],"document_id":chunk["document_id"],
        "filename":chunk["filename"],"page_number":chunk["page_number"],
        "rrf_score":round(chunk.get("rrf_score",0.0),6),
        "reranker_score":round(chunk["reranker_score"],6) if "reranker_score" in chunk else None,
    } for chunk in chunks]
    return {"question":request.question,"answer":generated_answer,"sources":sources}


@router.post("/answer")
def answer(request: RetrievalRequest, user_id: str = Depends(get_current_user_id)):
    authorize_query(request, user_id)
    with ai_admission.acquire(user_id):
        return _answer(request, user_id, request.question)


def _require_storage():
    if not saved.available():
        raise HTTPException(503, "Saved conversations are not configured yet.")


@router.get("/courses/{course_id}/conversations")
def conversations(course_id: UUID, user_id: str = Depends(get_current_user_id)):
    require_course_owner(str(course_id),user_id)
    _require_storage()
    return {"conversations":saved.list_chats(str(course_id),user_id)}


@router.post("/courses/{course_id}/conversations")
def create_conversation(course_id: UUID, user_id: str = Depends(get_current_user_id)):
    require_course_owner(str(course_id),user_id)
    _require_storage()
    try:
        chat=saved.create_chat(str(course_id),user_id)
    except saved.ConversationConflict as exc:
        raise HTTPException(409,str(exc)) from None
    if chat is None:
        raise HTTPException(404,"Course not found.")
    return chat


@router.get("/courses/{course_id}/conversations/{chat_id}")
def load_conversation(course_id: UUID, chat_id: UUID, user_id: str = Depends(get_current_user_id)):
    require_course_owner(str(course_id),user_id)
    _require_storage()
    chat=saved.load_chat(str(course_id),user_id,str(chat_id))
    if chat is None:
        raise HTTPException(404,"Saved conversation not found.")
    return chat


@router.delete("/courses/{course_id}/conversations/{chat_id}")
def delete_conversation(course_id: UUID, chat_id: UUID, user_id: str = Depends(get_current_user_id)):
    require_course_owner(str(course_id),user_id)
    _require_storage()
    if not saved.delete_chat(str(course_id),user_id,str(chat_id)):
        raise HTTPException(404,"Saved conversation not found.")
    return {"deleted":True}


@router.post("/conversation")
def conversation(request: ConversationRequest, user_id: str = Depends(get_current_user_id)):
    authorize_query(request, user_id)
    with ai_admission.acquire(user_id):
        history = request.history
        chat = None
        course = str(request.course_id)
        if request.conversation_id is not None:
            if history or request.expected_revision is None:
                raise HTTPException(400,"Saved chats use server-side history and require a revision.")
            _require_storage()
            chat = saved.load_chat(course,user_id,str(request.conversation_id))
            if chat is None:
                raise HTTPException(404,"Saved conversation not found.")
            if request.expected_revision != chat["revision"]:
                raise HTTPException(409,"Saved chat changed. Reload it before continuing.")
            if chat["revision"] >= saved.MAX_SAVED_TURNS:
                raise HTTPException(409,"This saved chat has 50 turns. Start a new chat.")
            history = select_saved_history(request.question,chat["turns"])
        elif request.expected_revision is not None:
            raise HTTPException(400,"A revision requires a saved conversation.")
        try:
            search, context, mode = build_context(request.question,history,request.mode)
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from None
        result = _answer(request,user_id,search,context)
        reply = {**result, **validate_citations(result["answer"],len(result["sources"])),
                 "context_mode":mode,"context_turns":len(context)}
        if chat is not None:
            if len(reply["answer"]) > 16000:
                raise HTTPException(502,"Answer too long to save. Nothing was saved.")
            try:
                summary=saved.append_turn(course,user_id,chat["id"],chat["revision"],reply)
            except saved.ConversationConflict as exc:
                raise HTTPException(409,str(exc)) from None
            return {**reply,"conversation":summary}
        return reply
