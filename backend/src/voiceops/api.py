"""The web API of the store."""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from voiceops.agent import ModelBusy, ModelDown, answer
from voiceops.auth import Customer, get_staff, log_in
from voiceops.db import create_tables, pool
from voiceops.limits import limit_chat, limit_login
from voiceops.monitor import get_stats
from voiceops.store import StoreError, close_case, list_cases
from voiceops.tools import run_tool
from voiceops.voice import read_recording, write_down


@asynccontextmanager
async def lifespan(app):
    pool.open()
    create_tables()
    yield
    pool.close()


app = FastAPI(title="VoiceOps store", lifespan=lifespan)


@app.exception_handler(StoreError)
def store_error(request: Request, error: StoreError):
    return JSONResponse(status_code=error.status_code, content={"detail": str(error)})


@app.exception_handler(ModelDown)
def model_down(request: Request, error: ModelDown):
    return JSONResponse(status_code=503, content={"detail": "The assistant is not available right now. Please try again soon."})


@app.exception_handler(ModelBusy)
def model_busy(request: Request, error: ModelBusy):
    return JSONResponse(status_code=503, headers={"Retry-After": "10"},
                        content={"detail": "Many customers are chatting right now. Please try again in 10 seconds."})


@app.get("/", include_in_schema=False)
def chat_page():
    return FileResponse(Path(__file__).parent / "chat.html")


@app.get("/health")
def health():
    with pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


class Login(BaseModel):
    username: Annotated[str, Field(min_length=1, max_length=200)]
    password: Annotated[str, Field(min_length=1, max_length=200)]


@app.post("/login")
def login(details: Login, request: Request):
    limit_login(request, details.username)
    return {"token": log_in(details.username, details.password)}


@app.post("/tools/{name}")
def use_tool(name: str, arguments: dict[str, Any], customer: Customer):
    return run_tool(customer["id"], name, arguments)


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, Field(min_length=1, max_length=2000)]


class Chat(BaseModel):
    messages: Annotated[list[Message], Field(min_length=1, max_length=30)]


@app.post("/chat", dependencies=[Depends(limit_chat)])
def chat(chat: Chat, customer: Customer):
    return answer(customer["id"], [message.model_dump() for message in chat.messages])


@app.post("/voice", dependencies=[Depends(limit_chat)])
def voice(recording: Annotated[bytes, Depends(read_recording)]):
    return {"text": write_down(recording)}


@app.get("/staff/cases", dependencies=[Depends(get_staff)])
def open_cases():
    return list_cases()


@app.post("/staff/cases/{case_id}/close", dependencies=[Depends(get_staff)])
def close(case_id: int):
    return close_case(case_id)


@app.get("/staff/stats", dependencies=[Depends(get_staff)])
def stats(hours: Annotated[int, Query(ge=1, le=24 * 30)] = 24):
    return get_stats(hours)
