"""FastAPI backend for the demo page."""

import threading
from dataclasses import replace
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .config import SLOTS, Settings, sandbox_settings
from .report import check_case
from .scenarios import DAY_SCRIPT, TEST_CASES
from .service import CallError, RepairService


class StartCall(BaseModel):
    visit_id: int


class Reply(BaseModel):
    text: str | None = Field(default=None, max_length=1000)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    svc = RepairService(settings)
    lock = threading.Lock()  # one change at a time is plenty for a local demo
    app = FastAPI(title="Repair call demo")
    sandbox: list[RepairService] = []

    def overview():
        if not svc.db.is_seeded_for_tomorrow():  # a long-running server crossed midnight
            svc.reset()
        visits = svc.db.visits()
        return {
            "engine": svc.brain.name,
            "date": visits[0]["visit_date"].isoformat(),
            "slots": SLOTS,
            "technicians": svc.db.technicians(),
            "visits": visits,
            "board": svc.db.board(),
            "waitlist": svc.db.waitlist(),
            "decisions": svc.logs.decisions(),
            "cases": [{"id": c["id"], "title": c["title"]} for c in TEST_CASES],
        }

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/")
    def home():
        return FileResponse(Path(__file__).parent / "static" / "index.html")

    @app.get("/api/overview")
    def get_overview():
        with lock:
            return overview()

    @app.post("/api/reset")
    def reset():
        with lock:
            svc.reset()
            return overview()

    @app.post("/api/run-day")
    def run_day():
        with lock:
            svc.reset()
            for visit_id, replies in DAY_SCRIPT.items():
                last = svc.run_script(visit_id, replies)
            return {"call": last, "overview": overview()}

    @app.get("/api/visits/{visit_id}/last-call")
    def last_call(visit_id: int):
        with lock:
            found = svc.logs.last_call(visit_id)
            if found is None:
                raise HTTPException(404, "This customer has not been called yet.")
            visit = svc.db.visit(visit_id)
            visit["visit_date"] = visit["visit_date"].isoformat()
            return {"waiting": False, "visit": visit, "path": [], "details": {}, "faq": [], "offered": [], **found}

    @app.post("/api/calls")
    def start(body: StartCall):
        with lock:
            try:
                return svc.start(body.visit_id)
            except CallError as err:
                raise HTTPException(409, str(err))

    @app.post("/api/calls/{call_id}/reply")
    def reply(call_id: str, body: Reply):
        with lock:
            try:
                return svc.reply(call_id, body.text)
            except CallError as err:
                raise HTTPException(409, str(err))

    @app.post("/api/cases/{case_id}")
    def run_case(case_id: int):
        case = next((c for c in TEST_CASES if c["id"] == case_id), None)
        if case is None:
            raise HTTPException(404, "No such test case.")
        with lock:
            if not sandbox:
                cfg = replace(sandbox_settings(), **{k: getattr(settings, k) for k in (
                    "google_api_key", "model", "embedding_model", "offline")})
                sandbox.append(RepairService(cfg, brain=svc.brain))
            call, saved, ok = check_case(sandbox[0], case)
            return {"call": call, "saved": saved, "passed": ok, "title": case["title"]}

    return app
