"""The single entry point used by the command line, the web page and the tests."""

import uuid

from langgraph.types import Command

from .brain import get_brain
from .config import Settings
from .db import Database
from .graph import build_graph
from .logs import LogStore
from .rag import KnowledgeBase
from .state import Services


class CallError(Exception):
    pass


class RepairService:
    def __init__(self, settings: Settings | None = None, brain=None):
        self.settings = settings or Settings()
        self.db = Database(self.settings.database_url)
        self.logs = LogStore(self.settings.mongo_url, self.settings.mongo_db)
        self.brain = brain or get_brain(self.settings)
        self.svc = Services(self.settings, self.db, self.logs, self.brain, KnowledgeBase(self.brain, self.settings))
        self.graph = build_graph(self.svc)
        self.active: dict[str, int] = {}  # call_id -> visit_id for calls in progress
        if not self.db.is_seeded_for_tomorrow():
            self.reset()

    def close(self):
        self.db.close()
        self.logs.close()

    def reset(self):
        self.db.reset()
        self.logs.reset()
        self.active.clear()

    @staticmethod
    def _config(call_id):
        return {"configurable": {"thread_id": call_id}, "metadata": {"thread_id": call_id}}

    def start(self, visit_id: int) -> dict:
        visit = self.db.visit(visit_id)
        if visit is None:
            raise CallError("That visit does not exist.")
        if visit["status"] != "booked" and not visit["do_not_call"]:
            raise CallError("This customer has already been called. Reset the demo to call again.")
        for old_id, old_visit in list(self.active.items()):  # restart an abandoned call
            if old_visit == visit_id:
                del self.active[old_id]
                self.graph.checkpointer.delete_thread(old_id)
        call_id = uuid.uuid4().hex[:12]
        visit["visit_date"] = visit["visit_date"].isoformat()
        self.active[call_id] = visit_id
        state = {"call_id": call_id, "visit": visit, "attempt": 1, "wrong_keys": 0, "follow_ups": 0,
                 "asked_again": False, "language": "english", "choice": "", "turns": [], "details": {},
                 "faq": [], "offered": [], "decisions": [], "path": []}
        return self._advance(call_id, state)

    def reply(self, call_id: str, text: str | None) -> dict:
        if call_id not in self.active:
            raise CallError("This call has ended. Start a new one.")
        return self._advance(call_id, Command(resume={"text": text}))

    def run_script(self, visit_id: int, replies: list[str | None]) -> dict:
        """Play a whole call from prepared replies. Running out of replies counts as silence."""
        call = self.start(visit_id)
        queue = list(replies)
        while call["waiting"]:
            call = self.reply(call["call_id"], queue.pop(0) if queue else None)
        return call

    def _advance(self, call_id, payload) -> dict:
        config = self._config(call_id)
        try:
            self.graph.invoke(payload, config)
        except Exception:
            self.active.pop(call_id, None)
            raise
        snap = self.graph.get_state(config)
        s = dict(snap.values)
        waiting = bool(snap.next)
        if not waiting:
            self.active.pop(call_id, None)
            self.graph.checkpointer.delete_thread(call_id)  # free memory once a call is over
        if s.get("turns") and s["turns"][0]["speaker"] == "agent":
            self.logs.save_transcript(call_id, s["visit"], s["turns"], "in_progress" if waiting else "completed")
        return {"call_id": call_id, "waiting": waiting, **{k: s.get(k) for k in (
            "visit", "stage", "attempt", "turns", "details", "faq", "offered", "decisions", "path")}}
