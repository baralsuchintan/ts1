"""CounselBot HTTP API. Identity comes from the session token only."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.access import (
    NEUTRAL_MESSAGE,
    ROLE_LABELS,
    ROLE_TEAMS,
    ROLES,
    SQL_ROLES,
    assigned_matters_for_display,
    collections_for,
    role_restricted_message,
)
from app.auth import User, authenticate, create_token, current_user
from app.config import DB_PATH
from app.llm import LlmNotConfigured
from app.rag import answer_from_chunks, retrieve_for_answer
from app.routing import route_question
from app.sql_rag import set_sql_role, sql_rag_chain
from app.store import close_client, collection_count, get_client

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
logger = logging.getLogger("counselbot.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if DB_PATH.exists():
        get_client()
    yield
    close_client()


app = FastAPI(title="CounselBot", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    username: str
    display_name: str
    role: str
    role_label: str
    team: str
    collections: list[str]
    matters: list[dict]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4000)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question is empty")
        return cleaned


class Source(BaseModel):
    source_document: str
    section_title: str
    collection: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    retrieval_type: Literal["hybrid_rag", "sql_rag"]
    role: str
    access_status: Literal["ok", "role_restricted", "no_accessible_results"]


def _profile(user: User) -> dict:
    return {
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "role_label": ROLE_LABELS[user.role],
        "team": user.team or ROLE_TEAMS[user.role],
        "collections": collections_for(user.role),
        "matters": assigned_matters_for_display(user.matters),
    }


@app.get("/health")
def health():
    chunks = None
    qdrant = "unavailable"
    try:
        chunks = collection_count()
        qdrant = "ready" if chunks else "empty"
    except Exception:
        logger.exception("qdrant health check failed")
    return {
        "status": "ok",
        "qdrant": qdrant,
        "chunks": chunks,
        "database": "ok" if DB_PATH.exists() else "missing",
    }


@app.post("/login", response_model=LoginResponse)
def login(body: LoginRequest):
    user = authenticate(body.username, body.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Unknown username or password")
    return LoginResponse(token=create_token(user), **_profile(user))


@app.get("/me")
def me(user: User = Depends(current_user)):
    return _profile(user)


@app.get("/collections/{role}")
def collections(role: str):
    if role not in ROLES:
        raise HTTPException(status_code=404, detail="Unknown role")
    return {"role": role, "collections": collections_for(role)}


@app.post("/chat", response_model=ChatResponse)
def chat(body: ChatRequest, user: User = Depends(current_user)):
    decision = route_question(body.question, user.role)
    logger.info(
        "chat user=%s role=%s route=%s",
        user.username,
        user.role,
        decision.kind,
    )

    if decision.kind == "role_restricted":
        return ChatResponse(
            answer=role_restricted_message(user.role, decision.subject_key or "sql"),
            sources=[],
            retrieval_type=decision.retrieval_type,
            role=user.role,
            access_status="role_restricted",
        )

    if decision.kind == "sql":
        if user.role not in SQL_ROLES:
            return ChatResponse(
                answer=role_restricted_message(user.role, "sql"),
                sources=[],
                retrieval_type="sql_rag",
                role=user.role,
                access_status="role_restricted",
            )
        set_sql_role(user.role)
        try:
            answer = sql_rag_chain(body.question, user.matters)
        except LlmNotConfigured as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return ChatResponse(
            answer=answer,
            sources=[],
            retrieval_type="sql_rag",
            role=user.role,
            access_status="ok",
        )

    if collection_count() in (None, 0):
        raise HTTPException(
            status_code=503,
            detail="The document index is empty. Run python scripts/ingest.py first.",
        )
    try:
        chunks = retrieve_for_answer(body.question, user.role, user.matters)
    except Exception as exc:
        logger.exception("retrieval failed")
        raise HTTPException(status_code=503, detail="Retrieval is unavailable.") from exc

    if not chunks:
        return ChatResponse(
            answer=NEUTRAL_MESSAGE,
            sources=[],
            retrieval_type="hybrid_rag",
            role=user.role,
            access_status="no_accessible_results",
        )

    try:
        answer = answer_from_chunks(body.question, chunks, user.matters)
    except LlmNotConfigured as exc:
        answer = (
            "These are the passages you are allowed to see. "
            "They are not summarised because no cloud language model is configured. "
            f"{exc}"
        )

    if answer.strip() == NEUTRAL_MESSAGE:
        return ChatResponse(
            answer=NEUTRAL_MESSAGE,
            sources=[],
            retrieval_type="hybrid_rag",
            role=user.role,
            access_status="no_accessible_results",
        )

    return ChatResponse(
        answer=answer,
        sources=[
            Source(
                source_document=chunk["source_document"],
                section_title=chunk["section_title"],
                collection=chunk["collection"],
            )
            for chunk in chunks
        ],
        retrieval_type="hybrid_rag",
        role=user.role,
        access_status="ok",
    )
