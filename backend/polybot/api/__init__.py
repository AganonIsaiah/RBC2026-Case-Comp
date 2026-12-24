"""FastAPI app: evaluate, scripted runs against the sample bot, review queue, benchmark."""

from __future__ import annotations

import threading
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from polybot.api.chatbot import ChatbotAdapter, SampleMapleBot
from polybot.api.store import Store
from polybot.bench import latest_payload
from polybot.config import Settings, load_settings
from polybot.pipeline import Pipeline
from polybot.schemas import EvalInput, Language


@lru_cache(maxsize=1)
def settings() -> Settings:
    return load_settings()


@lru_cache(maxsize=1)
def store() -> Store:
    return Store(settings().db_path)


@lru_cache(maxsize=1)
def pipeline() -> Pipeline:
    return Pipeline.from_settings(settings())


@lru_cache(maxsize=1)
def bot() -> SampleMapleBot:
    return SampleMapleBot(settings().fixtures_dir / "sample_bot.json")


app = FastAPI(title="PolyBot", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class EvaluateRequest(EvalInput):
    store: bool = Field(default=False, description="Also add the result to the review queue")
    force_llm: bool = False


class RunRequest(BaseModel):
    languages: list[Language] = Field(min_length=1)
    suite: str = "smoke"


class DecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str = ""
    corrected_text: str | None = None
    reviewer: str | None = None


@app.get("/api/meta")
def meta() -> dict:
    s = settings()
    return {
        "mode": s.mode,
        "demo_data": s.is_mock,
        "llm_model": "mock-llm" if s.is_mock else s.llm_model,
        "jev_model": "mock-jev" if s.is_mock else s.jev_model,
        "suites": {k: len(v) for k, v in bot().suites.items()},
        "chatbot": bot().name,
    }


@app.post("/api/evaluate")
def evaluate(req: EvaluateRequest) -> dict:
    inp = EvalInput(
        **req.model_dump(include={"language", "conversation", "approved_answer_en", "reply"})
    )
    res = pipeline().evaluate(inp, force_llm=req.force_llm).model_dump(mode="json")
    if req.store:
        res["evaluation_id"] = store().add_evaluation(None, None, res)
    return res


def _run_suite(
    run_id: str, adapter: ChatbotAdapter, case_ids: list[str], languages: list[Language]
) -> None:
    st, pipe = store(), pipeline()
    cases = bot().cases
    try:
        for sid in case_ids:
            case = cases[sid]
            for lang in languages:
                reply = adapter.reply(case, lang)
                inp = EvalInput(
                    language=lang,
                    conversation=case.conversation[lang.value],
                    approved_answer_en=case.approved_answer_en,
                    reply=reply,
                )
                res = pipe.evaluate(inp).model_dump(mode="json")
                st.add_evaluation(run_id, sid, res)
                st.advance_run(run_id)
        st.finish_run(run_id)
    except Exception as e:  # noqa: BLE001 - surfaced through GET /api/runs/{id}
        st.finish_run(run_id, error=f"{type(e).__name__}: {e}")


@app.get("/api/suites")
def suites() -> dict:
    return {"suites": {k: v for k, v in bot().suites.items()}}


@app.post("/api/runs")
def create_run(req: RunRequest) -> dict:
    b = bot()
    if req.suite not in b.suites:
        raise HTTPException(404, f"unknown suite {req.suite!r}; choose from {sorted(b.suites)}")
    case_ids = b.suites[req.suite]
    langs = list(dict.fromkeys(req.languages))
    rid = store().create_run(
        req.suite, [x.value for x in langs], len(case_ids) * len(langs), settings().is_mock
    )
    threading.Thread(target=_run_suite, args=(rid, b, case_ids, langs), daemon=True).start()
    return {"id": rid}


@app.get("/api/runs")
def list_runs() -> dict:
    return {"runs": store().list_runs()}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    run = store().get_run(run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    return run


@app.get("/api/reviews")
def reviews(
    language: Language | None = None,
    status: Literal["pending", "approved", "rejected"] | None = None,
    error_type: str | None = None,
    run_id: str | None = None,
    recommendation: Literal["pass", "fail", "unresolved"] | None = None,
    limit: int = Query(500, le=2000),
) -> dict:
    items = store().list_evaluations(
        language.value if language else None, status, error_type, run_id, recommendation, limit
    )
    return {"items": items}


@app.get("/api/reviews/{eid}")
def review(eid: int) -> dict:
    ev = store().get_evaluation(eid)
    if ev is None:
        raise HTTPException(404, "evaluation not found")
    return ev


@app.post("/api/reviews/{eid}/decision")
def decide(eid: int, req: DecisionRequest) -> dict:
    if store().get_evaluation(eid) is None:
        raise HTTPException(404, "evaluation not found")
    if req.decision == "reject" and not req.reason.strip():
        raise HTTPException(422, "a reason is required to reject")
    return store().add_decision(
        eid, req.decision, req.reason.strip(), req.corrected_text, req.reviewer
    )


@app.get("/api/benchmark/latest")
def benchmark_latest() -> dict:
    return latest_payload(settings().results_dir)


@app.get("/api/benchmark/files/{run}/{name}")
def benchmark_file(run: str, name: str) -> FileResponse:
    base = settings().results_dir.resolve()
    f = (base / run / name).resolve()
    if base not in f.parents or not f.is_file() or f.suffix not in (".png", ".csv", ".json"):
        raise HTTPException(404, "not found")
    return FileResponse(f)


# Serve the built frontend when present (Docker image / `npm run build`).
_DIST = Path(__file__).resolve().parents[3] / "frontend" / "dist"
if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        target = (_DIST / path).resolve()
        if path and _DIST.resolve() in target.parents and target.is_file():
            return FileResponse(target)
        return FileResponse(_DIST / "index.html")
