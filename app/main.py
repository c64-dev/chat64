"""FastAPI app for Chat64."""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

import ssl
from urllib.error import URLError
from urllib.request import Request as UrlRequest
from urllib.request import urlopen

from . import __version__
from .config import BASE_DIR, PROVIDERS, Settings, resolve_keep
from .games import (
    GameCatalogError,
    add_game_from_c64online_page,
    add_game_from_url,
    delete_game,
    game_image_url,
    list_games,
    local_game_path,
    resolve_game,
    update_game_title,
    _open_public_url,
)
from .llm import ChatMessage
from .provider_manager import ProviderManager
from .storage import delete_session, get_session, list_sessions, new_id, save_session

app = FastAPI(title="Chat64", version=__version__)

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

manager = ProviderManager()


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(default_factory=list)
    session_id: str | None = None


class SettingsRequest(BaseModel):
    provider: str
    system_prompt: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    openai_api_key: str | None = None
    openai_model: str | None = None
    anthropic_api_key: str | None = None
    anthropic_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None


class SessionPayload(BaseModel):
    title: str | None = None
    messages: list[ChatMessage] = Field(default_factory=list)
    tokens: int = 0


class AddGameRequest(BaseModel):
    page_url: str = Field(min_length=1, max_length=500)
    title: str = Field(default="", max_length=100)


class UpdateGameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100)


@app.get("/")
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@app.get("/api/status")
async def status() -> JSONResponse:
    return JSONResponse(manager.status())


@app.get("/api/settings")
async def get_settings() -> JSONResponse:
    return JSONResponse(manager.settings.public_dict())


@app.post("/api/settings")
async def post_settings(payload: SettingsRequest) -> JSONResponse:
    current = manager.settings
    if payload.provider not in PROVIDERS:
        return JSONResponse({"error": "Unknown provider"}, status_code=400)

    provider = payload.provider.strip().lower()
    new_settings = Settings(
        provider=provider,
        system_prompt=(payload.system_prompt or current.system_prompt).strip(),
        max_history_messages=current.max_history_messages,
        gemini_api_key=resolve_keep(current.gemini_api_key, payload.gemini_api_key),
        gemini_model=(payload.gemini_model or current.gemini_model).strip(),
        openai_api_key=resolve_keep(current.openai_api_key, payload.openai_api_key),
        openai_model=(payload.openai_model or current.openai_model).strip(),
        anthropic_api_key=resolve_keep(current.anthropic_api_key, payload.anthropic_api_key),
        anthropic_model=(payload.anthropic_model or current.anthropic_model).strip(),
        ollama_base_url=(payload.ollama_base_url or current.ollama_base_url).strip(),
        ollama_model=(payload.ollama_model or current.ollama_model).strip(),
    )
    manager.apply(new_settings)
    return JSONResponse({"ok": True, **manager.settings.public_dict()})


@app.get("/api/sessions")
async def sessions() -> JSONResponse:
    return JSONResponse(list_sessions())


@app.post("/api/sessions")
async def create_session(payload: SessionPayload | None = None) -> JSONResponse:
    session_id = new_id()
    title = (payload.title if payload else None) or "New chat"
    session = save_session(session_id, title, [], 0)
    return JSONResponse(session, status_code=201)


@app.get("/api/sessions/{session_id}")
async def read_session(session_id: str) -> JSONResponse:
    session = get_session(session_id)
    if session is None:
        return JSONResponse({"error": "Session not found"}, status_code=404)
    return JSONResponse(session)


@app.put("/api/sessions/{session_id}")
async def update_session(session_id: str, payload: SessionPayload) -> JSONResponse:
    title = (payload.title or "").strip() or "New chat"
    session = save_session(
        session_id, title, [asdict(m) for m in payload.messages], payload.tokens
    )
    return JSONResponse(session)


@app.delete("/api/sessions/{session_id}")
async def remove_session(session_id: str) -> JSONResponse:
    if not delete_session(session_id):
        return JSONResponse({"error": "Session not found"}, status_code=404)
    return JSONResponse({"ok": True})


@app.get("/api/games")
async def games() -> JSONResponse:
    return JSONResponse({"games": list_games()})


@app.post("/api/games/add")
async def games_add(payload: AddGameRequest) -> JSONResponse:
    try:
        from urllib.parse import urlparse
        parsed = urlparse(payload.page_url)
        if parsed.hostname in {"c64online.com", "www.c64online.com"} and parsed.path.startswith("/c64-games/"):
            game = await asyncio.to_thread(add_game_from_c64online_page, payload.page_url)
        else:
            game = await asyncio.to_thread(add_game_from_url, payload.page_url, payload.title)
    except GameCatalogError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"game": game}, status_code=201)


@app.put("/api/games/{slug}")
async def games_update(slug: str, payload: UpdateGameRequest) -> JSONResponse:
    try:
        game = await asyncio.to_thread(update_game_title, slug, payload.title)
    except GameCatalogError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    if game is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse({"game": game})


@app.delete("/api/games/{slug}")
async def games_delete(slug: str) -> JSONResponse:
    deleted = await asyncio.to_thread(delete_game, slug)
    if not deleted:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse({"deleted": slug})


@app.get("/api/games/resolve")
async def games_resolve(q: str = "") -> JSONResponse:
    game = resolve_game(q)
    if game is None:
        return JSONResponse({"error": "not_found", "query": q}, status_code=404)
    return JSONResponse({"game": game})


# EmulatorJS probes ROM URLs with HEAD before downloading them with GET.
@app.api_route("/api/games/file", methods=["GET", "HEAD"])
@app.api_route("/api/games/{source}/{file}", methods=["GET", "HEAD"])
async def games_file(request: Request, source: str = "", file: str = ""):
    url = game_image_url(source, file)
    local_path = local_game_path(source, file)
    if not url or local_path is None:
        return StreamingResponse(iter([b""]), status_code=400, media_type="application/octet-stream")

    if local_path.is_file():
        data = local_path.read_bytes()
    else:
        def fetch():
            req = UrlRequest(url, headers={"User-Agent": "Chat64/1.0 (+local)"})
            if source != "c64online":
                with _open_public_url(req, timeout=20) as resp:
                    payload = resp.read()
                local_path.parent.mkdir(parents=True, exist_ok=True)
                local_path.write_bytes(payload)
                return payload
            context = ssl.create_default_context()
            try:
                import certifi
                context = ssl.create_default_context(cafile=certifi.where())
            except Exception:
                # Fall back to default context; on some macOS Python installs
                # certs may be unavailable. The source is whitelisted.
                pass
            with urlopen(req, timeout=20, context=context) as resp:
                payload = resp.read()
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_bytes(payload)
            return payload

        try:
            data = await asyncio.to_thread(fetch)
        except (URLError, TimeoutError, OSError):
            return StreamingResponse(iter([b""]), status_code=502, media_type="application/octet-stream")

    headers = {
        "Content-Disposition": f"inline; filename=\"{file}\"",
        "Cache-Control": "public, max-age=3600",
        "X-Game-Source": source,
        "Content-Length": str(len(data)),
    }
    if request.method == "HEAD":
        return Response(content=b"", media_type="application/octet-stream", headers=headers)
    return StreamingResponse(iter([data]), media_type="application/octet-stream", headers=headers)


@app.post("/api/chat")
async def chat(payload: ChatRequest) -> StreamingResponse:
    messages = payload.messages[-manager.settings.max_history_messages :]
    if not messages or messages[-1].role != "user":
        return StreamingResponse(
            iter(["EVENT ERROR {\"message\": \"Last message must be from the user\"}\n\n"]),
            media_type="text/plain",
        )

    async def stream():
        try:
            usage = None
            async for event in manager.stream(messages, payload.session_id):
                if event.startswith("EVENT USAGE "):
                    try:
                        usage = json.loads(event[len("EVENT USAGE ") :])
                    except ValueError:
                        usage = None
                yield event
            yield f"EVENT DONE {json.dumps({'usage': usage})}\n\n"
        except Exception as exc:
            yield f"EVENT ERROR {json.dumps({'message': str(exc)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(stream(), media_type="text/plain; charset=utf-8")
