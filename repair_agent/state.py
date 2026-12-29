"""The shared state that travels through the LangGraph flow, plus small helpers."""

from typing import TypedDict

from .guards import apply_guards, detect_language
from .messages import say
from .schemas import ExtractedReply


def blank_reply(language: str) -> ExtractedReply:
    return ExtractedReply(language=language, intent="unclear", appliance_problem=None, landmark=None,
                          preferred_slot=None, time_mentioned=None, time_is_unclear=False, is_urgent=False,
                          urgency_reason=None, question=None)


class CallState(TypedDict, total=False):
    call_id: str
    visit: dict            # the booking and customer being called
    stage: str             # menu | details | clarify | offer
    choice: str            # confirm | reschedule
    attempt: int
    wrong_keys: int
    follow_ups: int
    asked_again: bool
    language: str
    turns: list[dict]      # full transcript
    reply: str | None      # latest customer input; None means silence
    details: dict          # problem, landmark and slot collected so far
    question: str | None
    faq: list[dict]
    offered: list[str]
    outcome: dict          # what the decision agent should act on
    decisions: list[dict]
    path: list[str]        # nodes visited, shown on the demo page
    next: str              # where conditional routing sends us


class ModelFailed(Exception):
    pass


class Step:
    """Collects the changes one node makes, then returns them as a state update."""

    def __init__(self, state: CallState, node: str):
        self.s = dict(state)
        self.s["turns"] = list(state.get("turns", []))
        self.s["details"] = dict(state.get("details", {}))
        self.s["path"] = [*state.get("path", []), node]

    def tell(self, message: str, /, **values):
        self.add("agent", say(message, self.s.get("language", "english"), **values))

    def add(self, speaker: str, text: str):
        self.s["turns"].append({"speaker": speaker, "text": text})

    def go(self, node: str, stage: str | None = None) -> dict:
        if stage:
            self.s["stage"] = stage
        self.s["next"] = node
        return self.s

    def finish(self, kind: str, reason: str = "", urgent: bool = False) -> dict:
        self.s["outcome"] = {"kind": kind, "reason": reason, "urgent": urgent}
        return self.go("decision_agent")

    def handoff(self, reason: str, urgent: bool = False) -> dict:
        return self.finish("handoff", reason, urgent)


class Services:
    """Everything the agents share: databases, model and knowledge base."""

    def __init__(self, settings, db, logs, brain, kb):
        self.settings, self.db, self.logs, self.brain, self.kb = settings, db, logs, brain, kb

    def last_question(self, step: Step) -> str:
        return next((t["text"] for t in reversed(step.s["turns"]) if t["speaker"] == "agent"), "")

    def understand(self, step: Step, text: str):
        """Turn free text into structured JSON, save it, and remember the language."""
        v = step.s["visit"]
        step.s["language"] = detect_language(text)
        context = {"appliance": v["appliance"], "booked_slot": v["slot"],
                   "asked": self.last_question(step), "offered": ", ".join(step.s.get("offered") or [])}
        try:
            extracted = self.brain.extract(text, context)
        except Exception as err:
            error = self.model_error(err)
            # Opt-outs and safety risks are still handled if the model is down.
            fallback = apply_guards(blank_reply(step.s["language"]), text)
            if self.settings.fail_fast or not (fallback.intent == "do_not_call" or fallback.is_urgent):
                raise error
            extracted = fallback
        extracted = apply_guards(extracted, text)
        step.s["language"] = extracted.language
        self.logs.save_extraction(step.s["call_id"], v["id"], text, extracted.model_dump(), self.brain.name)
        return extracted

    def model_error(self, err: Exception) -> Exception:
        return err if self.settings.fail_fast else ModelFailed(f"{type(err).__name__}: {err}"[:300])

    def record(self, step: Step, stage: str, response: str):
        self.db.save_response(step.s["visit"]["id"], step.s["call_id"], step.s["attempt"], stage,
                              step.s.get("reply"), response)

    def common_exits(self, step: Step, r) -> dict | None:
        """Situations that end the conversation no matter which agent is listening."""
        if r.intent == "do_not_call":
            self.db.mark_do_not_call(step.s["visit"]["customer_id"])  # honoured immediately
            if r.is_urgent:
                step.tell("safety")
            return step.finish("opted_out")
        if r.is_urgent:
            step.s["details"]["appliance_problem"] = r.appliance_problem or r.urgency_reason
            step.tell("safety")
            why = (r.urgency_reason or "reported by customer").rstrip(".")
            return step.handoff(f"Urgent safety risk: {why}.", urgent=True)
        if r.intent == "talk_to_human":
            return step.handoff("Customer asked to speak with a person.")
        if r.intent == "cancel":
            return step.finish("cancel")
        return None
