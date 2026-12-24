"""
JARVIS REST + WebSocket API (requirement #13).

`create_app()` is a factory (not a module-level singleton) specifically so
tests can spin up an isolated instance with its own temp data directory --
real unit tests exercise this exact app via FastAPI's TestClient.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

_WEB_DIR = Path(__file__).resolve().parent.parent / "web"

from ..agent import ExecutionLog, JarvisBrain, Planner
from ..config import Settings
from ..memory import MemoryStore
from ..tools import build_default_registry
from .auth import require_api_key
from .rate_limit import RateLimiter


class ChatRequest(BaseModel):
    message: str
    confirm_dangerous: bool = False


class MemoryWrite(BaseModel):
    kind: str
    value: Any
    key: Optional[str] = None


class MemoryCorrect(BaseModel):
    value: Any


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    registry = build_default_registry()
    memory = MemoryStore(settings.data_dir / "memory.db")
    execution_log = ExecutionLog(settings.data_dir)
    planner = Planner(registry, gemini_api_key=settings.gemini_api_key, gemini_model=settings.gemini_model)

    app = FastAPI(
        title="JARVIS API",
        description=(
            "Local personal-assistant API. Bound to localhost by default; "
            "see JARVIS_ALLOW_REMOTE / JARVIS_API_KEY in the README before "
            "exposing it to another device."
        ),
        version="0.1.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1", "http://localhost"] if not settings.allow_remote else ["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    limiter = RateLimiter(settings.rate_limit_per_minute)
    app.state.registry = registry
    app.state.memory = memory
    app.state.execution_log = execution_log
    app.state.planner = planner
    app.state.settings = settings

    def make_brain(confirm_dangerous: bool) -> JarvisBrain:
        return JarvisBrain(
            registry, planner, memory, execution_log, confirm_fn=lambda cat, step: confirm_dangerous
        )

    @app.middleware("http")
    async def rate_limit_mw(request: Request, call_next):
        client = request.client.host if request.client else "unknown"
        if not limiter.allow(client):
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded"})
        return await call_next(request)

    if _WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(_WEB_DIR)), name="static")

        @app.get("/")
        def ui_index():
            return FileResponse(str(_WEB_DIR / "index.html"))

        @app.get("/service-worker.js")
        def service_worker():
            # Served at the root path (not /static/...) so its default
            # scope covers the whole app ("/"), letting the PWA control
            # every page it serves.
            return FileResponse(str(_WEB_DIR / "service-worker.js"), media_type="application/javascript")

    @app.get("/health")
    def health():
        return {"status": "ok", "llm_available": planner.llm_available()[0]}

    @app.get("/tools", dependencies=[Depends(require_api_key)])
    def list_tools():
        return registry.status()

    @app.post("/chat", dependencies=[Depends(require_api_key)])
    def chat(req: ChatRequest):
        brain = make_brain(req.confirm_dangerous)
        result = brain.handle(req.message)
        return result.to_dict()

    @app.get("/memory", dependencies=[Depends(require_api_key)])
    def list_memory(kind: Optional[str] = None):
        return [m.to_dict() for m in memory.recall(kind=kind)]

    @app.post("/memory", dependencies=[Depends(require_api_key)])
    def add_memory(body: MemoryWrite):
        return memory.remember(body.kind, body.value, key=body.key).to_dict()

    @app.put("/memory/{memory_id}", dependencies=[Depends(require_api_key)])
    def correct_memory(memory_id: str, body: MemoryCorrect):
        if not memory.correct(memory_id, body.value):
            raise HTTPException(404, "memory not found")
        return memory.get(memory_id).to_dict()

    @app.delete("/memory/{memory_id}", dependencies=[Depends(require_api_key)])
    def delete_memory(memory_id: str):
        if not memory.forget(memory_id):
            raise HTTPException(404, "memory not found")
        return {"deleted": memory_id}

    @app.delete("/memory", dependencies=[Depends(require_api_key)])
    def delete_all_memory(kind: Optional[str] = None):
        return {"deleted_count": memory.forget_all(kind=kind)}

    @app.get("/logs", dependencies=[Depends(require_api_key)])
    def logs(n: int = 100):
        return execution_log.tail(n)

    @app.websocket("/ws/chat")
    async def ws_chat(websocket: WebSocket):
        await websocket.accept()
        if settings.api_key:
            sent_key = websocket.query_params.get("api_key")
            if sent_key != settings.api_key:
                await websocket.close(code=4401)
                return
        try:
            while True:
                data = await websocket.receive_json()
                message = data.get("message", "")
                confirm_dangerous = bool(data.get("confirm_dangerous", False))
                brain = make_brain(confirm_dangerous)

                await websocket.send_json({"event": "thinking", "command": message})
                memories = [m.to_dict() for m in memory.recall(kind="preference")]
                plan = planner.plan(message, history=brain.history, memories=memories)
                await websocket.send_json({"event": "plan", "summary": plan.summary, "steps": [s.__dict__ for s in plan.steps]})

                if plan.clarification_needed and not plan.steps:
                    await websocket.send_json({"event": "clarification", "question": plan.clarification_needed})
                    continue

                from ..agent.brain import TurnResult

                result = TurnResult(command=message, plan_summary=plan.summary)
                for step in plan.steps:
                    outcome = brain._execute_step(step)
                    result.outcomes.append(outcome)
                    await websocket.send_json({"event": "step", **outcome.to_dict()})
                result.report = brain._summarize(result)
                await websocket.send_json({"event": "done", **result.to_dict()})
        except WebSocketDisconnect:
            pass

    return app
