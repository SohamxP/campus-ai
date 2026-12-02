from uuid import UUID
from typing import Literal
from contextlib import aclosing
import json
from time import perf_counter

import anyio
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from psycopg import OperationalError
from psycopg_pool import PoolTimeout, TooManyRequests
from openai import APIError
from app.observability import emit
from app.services.streaming_service import stream_generate
from app.services.answer_blocks import answer_blocks
from app.db.database import get_connection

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
from app.services.generation_service import generate_grounded_answer, build_answer_prompt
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


def _retrieve_answer_chunks(request,user_id,search_question):
    vector=query_cache.get(user_id,str(request.course_id),search_question,create_embedding)
    retrieve_chunks=retrieve_reranked_chunks if settings.enable_reranker else retrieve_hybrid_chunks
    return retrieve_chunks(course_id=str(request.course_id),question=search_question,
                           query_embedding=vector,limit=request.limit)


def _source_metadata(chunks):
    return [{
        "chunk_id":chunk["chunk_id"],"document_id":chunk["document_id"],
        "filename":chunk["filename"],"page_number":chunk["page_number"],
        "rrf_score":round(chunk.get("rrf_score",0.0),6),
        "reranker_score":round(chunk["reranker_score"],6) if "reranker_score" in chunk else None,
    } for chunk in chunks]


def _answer(request,user_id,search_question,history=None):
    chunks=_retrieve_answer_chunks(request,user_id,search_question)
    if not chunks:
        return {"question":request.question,"answer":"I could not find relevant course material for this question.","sources":[]}
    kwargs={"question":request.question,"chunks":chunks,"user_id":user_id}
    if history:
        kwargs["history"]=history
    return {"question":request.question,"answer":generate_grounded_answer(**kwargs),"sources":_source_metadata(chunks)}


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
    return {**chat,"turns":[{**t,"blocks":answer_blocks(t["answer"])} for t in chat["turns"]]}


@router.delete("/courses/{course_id}/conversations/{chat_id}")
def delete_conversation(course_id: UUID, chat_id: UUID, user_id: str = Depends(get_current_user_id)):
    require_course_owner(str(course_id),user_id)
    _require_storage()
    if not saved.delete_chat(str(course_id),user_id,str(chat_id)):
        raise HTTPException(404,"Saved conversation not found.")
    return {"deleted":True}


def _prepare_conversation(request,user_id):
    history=request.history
    chat=None
    course=str(request.course_id)
    if request.conversation_id is not None:
        if history or request.expected_revision is None:
            raise HTTPException(400,"Saved chats use server-side history and require a revision.")
        _require_storage()
        chat=saved.load_chat(course,user_id,str(request.conversation_id))
        if chat is None:
            raise HTTPException(404,"Saved conversation not found.")
        if request.expected_revision!=chat["revision"]:
            raise HTTPException(409,"Saved chat changed. Reload it before continuing.")
        if chat["revision"]>=saved.MAX_SAVED_TURNS:
            raise HTTPException(409,"This saved chat has 50 turns. Start a new chat.")
        history=select_saved_history(request.question,chat["turns"])
    elif request.expected_revision is not None:
        raise HTTPException(400,"A revision requires a saved conversation.")
    try:
        search,context,mode=build_context(request.question,history,request.mode)
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from None
    return search,context,mode,chat


def _finish_conversation(request,user_id,result,context,mode,chat):
    reply={**result,**validate_citations(result["answer"],len(result["sources"])),
           "context_mode":mode,"context_turns":len(context)}
    if len(reply["answer"])>16000:
        raise HTTPException(502,"Answer too long. Nothing was saved.")
    # Blocks are derived from normalized citations; persist only the original compatible shape.
    blocks=answer_blocks(reply["answer"])
    if chat is not None:
        try:
            summary=saved.append_turn(str(request.course_id),user_id,chat["id"],chat["revision"],reply)
        except saved.ConversationConflict as exc:
            raise HTTPException(409,str(exc)) from None
        reply["conversation"]=summary
    return {**reply,"blocks":blocks}


@router.post("/conversation")
def conversation(request: ConversationRequest,user_id: str=Depends(get_current_user_id)):
    authorize_query(request,user_id)
    with ai_admission.acquire(user_id):
        search,context,mode,chat=_prepare_conversation(request,user_id)
        return _finish_conversation(request,user_id,_answer(request,user_id,search,context),context,mode,chat)


def _event(kind, data):
    return "event: "+kind+"\ndata: "+json.dumps(jsonable_encoder(data),ensure_ascii=True,separators=(",",":"))+"\n\n"


class ManagedStreamingResponse(StreamingResponse):
    async def stream_response(self,send):
        try:
            await super().stream_response(send)
        finally:
            # A failed socket write must release the async iterator and provider connection.
            with anyio.CancelScope(shield=True):
                await self.body_iterator.aclose()


@router.post("/conversation/stream")
async def conversation_stream(request: ConversationRequest,user_id: str=Depends(get_current_user_id)):
    await anyio.to_thread.run_sync(authorize_query,request,user_id)

    async def events():
        started=perf_counter()
        try:
            with ai_admission.acquire(user_id):
                yield _event("status",{"stage":"retrieving"})
                search,context,mode,chat=await anyio.to_thread.run_sync(_prepare_conversation,request,user_id)
                chunks=await anyio.to_thread.run_sync(_retrieve_answer_chunks,request,user_id,search)
                sources=_source_metadata(chunks)
                if not chunks:
                    answer="I could not find relevant course material for this question."
                else:
                    yield _event("status",{"stage":"generating"})
                    pieces=[]
                    async with aclosing(stream_generate(build_answer_prompt(request.question,chunks,context),user_id)) as stream:
                        async for text in stream:
                            if not pieces:
                                emit("stream_first_text",elapsed_ms=round((perf_counter()-started)*1000,2))
                            pieces.append(text)
                            yield _event("delta",{"text":text})
                    answer="".join(pieces).strip()
                    if not answer:
                        raise HTTPException(502,"AI returned an empty response.")
                result={"question":request.question,"answer":answer,"sources":sources}
                # Cancellation before completion never appends a partial answer. A disconnect
                # during the final transaction can still leave a completed saved turn.
                reply=await anyio.to_thread.run_sync(_finish_conversation,request,user_id,result,context,mode,chat)
                emit("stream_complete",elapsed_ms=round((perf_counter()-started)*1000,2))
                yield _event("complete",reply)
        except HTTPException as exc:
            yield _event("error",{"status":exc.status_code,"message":exc.detail})
        except (OperationalError,PoolTimeout,TooManyRequests,APIError):
            yield _event("error",{"status":503,"message":"A dependency is temporarily unavailable. Reload saved chats before retrying."})
        except Exception:
            # Never emit provider/SQL exception content.
            emit("stream_failed")
            yield _event("error",{"status":500,"message":"Could not complete the answer. Reload saved chats before retrying."})
    return ManagedStreamingResponse(events(),media_type="text/event-stream",
                                    headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})


@router.get("/courses/{course_id}/sources/{chunk_id}")
def source_excerpt(course_id: UUID,chunk_id: UUID,user_id: str=Depends(get_current_user_id)):
    require_course_owner(str(course_id),user_id)
    with get_connection() as conn:
        row=conn.execute("""
            SELECT dc.id,d.id,d.filename,dc.page_number,left(dc.content,1800)
            FROM public.document_chunks dc JOIN public.documents d
              ON d.id=dc.document_id AND d.course_id=dc.course_id
            JOIN public.courses c ON c.id=dc.course_id
            WHERE dc.id=%s AND dc.course_id=%s AND c.user_id=%s AND d.status='ready'
        """,(str(chunk_id),str(course_id),user_id)).fetchone()
    if row is None:
        raise HTTPException(404,"Source is no longer available in this course.")
    return {"chunk_id":str(row[0]),"document_id":str(row[1]),"filename":row[2],"page_number":row[3],"excerpt":row[4]}
