"""The three agents. Each one is a node in the LangGraph flow (see graph.py)."""

from langgraph.graph import END

from .config import MAX_CALL_ATTEMPTS, MAX_FOLLOW_UPS, MAX_WRONG_KEYS, SLOTS
from .messages import field_list, say, slot_label
from .state import CallState, Services, Step

KEYS = {"1": "confirm", "2": "cancel", "3": "reschedule"}
FIELDS = ("appliance_problem", "landmark", "preferred_slot")


def ask_for_details(step: Step, fields) -> dict:
    lang = step.s["language"]
    booked = step.s["visit"]["slot"] if step.s["choice"] == "confirm" else None
    step.tell("ask", fields=field_list(list(fields), lang, booked))
    return step.go("wait_for_customer", "details")


def accept_choice(step: Step, choice: str) -> dict:
    if choice == "cancel":
        return step.finish("cancel")
    step.s["choice"] = choice
    step.tell(f"chose_{choice}")
    return ask_for_details(step, FIELDS)


def is_key(text: str) -> bool:
    return len(text) <= 3 and (text.isdigit() or text in ("*", "#"))


def continue_or_handoff(svc: Services, step: Step, asked_before: bool = True) -> dict:
    """After a reply: ask for what is missing, offer other slots, or go to the decision."""
    visit, details = step.s["visit"], step.s["details"]
    slot = details.get("preferred_slot")

    if not slot and step.s["choice"] == "confirm":
        slot = details["preferred_slot"] = visit["slot"]

    if slot and slot != visit["slot"]:
        free = svc.db.free_slots(visit["id"])
        if slot not in free:
            reason = f"Requested slot {SLOTS[slot]} is full"
            if not free or step.s["stage"] == "offer":
                return step.handoff(f"{reason} and no other slot was agreed; original slot kept on hold.")
            lang = step.s["language"]
            details["preferred_slot"] = None
            step.s["offered"] = free
            step.tell("offer", slot=slot_label(slot, lang), free=", ".join(slot_label(f, lang) for f in free))
            return step.go("wait_for_customer", "offer")

    if slot == visit["slot"] and step.s["choice"] == "reschedule":
        details["preferred_slot"] = None  # asking to reschedule into the same slot is not a new time

    missing = [f for f in FIELDS if not details.get(f)]
    if missing:
        if step.s["asked_again"]:
            names = ", ".join(f.replace("_", " ") for f in missing)
            return step.handoff(f"Could not collect {names} after asking twice.")
        step.s["asked_again"] = asked_before
        return ask_for_details(step, missing)

    return step.finish("confirm" if details["preferred_slot"] == visit["slot"] else "move")


# ---------------------------------------------------------------- 1. Calling agent

def start_call(svc: Services, state: CallState) -> dict:
    step = Step(state, "start_call")
    v = state["visit"]
    if v["do_not_call"]:
        step.add("system", f"{v['name']} is on the do-not-call list, so no call was made.")
        return step.go(END)
    step.tell("greeting", name=v["name"].split()[0], appliance=v["appliance"], slot=slot_label(v["slot"]))
    return step.go("wait_for_customer", "menu")


def calling_agent(svc: Services, state: CallState) -> dict:
    step, text = Step(state, "calling_agent"), state["reply"]
    v = state["visit"]

    if text is None:  # silence
        svc.record(step, "menu", "no_answer")
        if state["attempt"] < MAX_CALL_ATTEMPTS:
            step.s["attempt"] += 1
            step.add("system", "No answer. Trying once more.")
            step.tell("greeting", name=v["name"].split()[0], appliance=v["appliance"],
                      slot=slot_label(v["slot"]))
            return step.go("wait_for_customer")
        return step.finish("no_answer")

    if text in KEYS:
        svc.record(step, "menu", KEYS[text])
        return accept_choice(step, KEYS[text])

    if is_key(text):
        svc.record(step, "menu", "wrong_key")
        step.s["wrong_keys"] += 1
        if step.s["wrong_keys"] >= MAX_WRONG_KEYS:
            return step.handoff(f"No valid choice from the customer after {MAX_WRONG_KEYS} tries.")
        step.tell("wrong_key", key=text)
        step.tell("menu")
        return step.go("wait_for_customer")

    # The customer spoke instead of pressing a key.
    r = svc.understand(step, text)
    svc.record(step, "menu", r.intent)
    if (done := svc.common_exits(step, r)) is not None:
        return done
    _merge(step, r)
    if r.intent in ("confirm", "reschedule"):
        if r.question or r.preferred_slot or r.time_is_unclear:
            step.s["choice"] = r.intent
            step.tell(f"chose_{r.intent}")
            step.s["stage"] = "details"
            return after_reply(svc, step, r, asked_before=False)
        return accept_choice(step, r.intent)
    if r.intent == "unavailable":
        step.s["choice"] = "reschedule"
        step.tell("clarify")
        return step.go("wait_for_customer", "clarify")
    if r.question:
        step.s["question"] = r.question
        return step.go("faq_lookup")
    step.s["wrong_keys"] += 1  # an unusable spoken reply counts like a wrong key
    if step.s["wrong_keys"] >= MAX_WRONG_KEYS:
        return step.handoff(f"No valid choice from the customer after {MAX_WRONG_KEYS} tries.")
    step.tell("menu")
    return step.go("wait_for_customer", "menu")


def _merge(step: Step, r):
    for f in FIELDS:
        if getattr(r, f):
            step.s["details"][f] = getattr(r, f)


# ---------------------------------------------------------------- 2. Detail agent

def detail_agent(svc: Services, state: CallState) -> dict:
    step, text, stage = Step(state, "detail_agent"), state["reply"], state["stage"]

    if text is None:
        svc.record(step, "details", "no_response")
        if stage == "offer":
            return step.handoff("Requested slot is full and the customer did not pick another; original slot on hold.")
        if stage == "clarify":
            return step.handoff("Customer will not be home and did not say whether to cancel or reschedule.")
        return step.handoff("Customer stopped responding before giving all details.")

    step.s["follow_ups"] += 1
    if stage == "clarify" and text in ("2", "3"):
        svc.record(step, "details", KEYS[text])
        if text == "2":
            return step.finish("cancel")
        _start_reschedule(step)
        return ask_for_details(step, [f for f in FIELDS if not step.s["details"].get(f)])

    if stage == "offer" and text in state["offered"]:  # picked one of the offered slots directly
        svc.record(step, "details", "accepted_offer")
        step.s["details"]["preferred_slot"] = text
        return continue_or_handoff(svc, step)

    r = svc.understand(step, text)
    svc.record(step, "details", "urgent" if r.is_urgent and r.intent != "do_not_call" else r.intent)
    if (done := svc.common_exits(step, r)) is not None:
        return done
    if step.s["follow_ups"] > MAX_FOLLOW_UPS:
        return step.handoff("The conversation went on too long without a clear result.")
    _merge(step, r)

    if stage == "clarify":
        if r.intent == "reschedule" or (r.preferred_slot and r.intent != "unavailable"):
            _start_reschedule(step)
            return after_reply(svc, step, r, asked_before=False)
        return step.handoff("Customer will not be home and did not clearly choose cancel or reschedule.")

    if stage == "offer":
        if r.preferred_slot in state["offered"]:
            return continue_or_handoff(svc, step)
        return step.handoff("Requested slot is full and the alternatives did not suit the customer; "
                            "original slot kept on hold.")

    if r.intent == "unavailable":
        step.s["choice"] = "reschedule"  # the earlier confirmation no longer counts
        step.s["details"]["preferred_slot"] = None
        step.tell("clarify")
        return step.go("wait_for_customer", "clarify")
    if r.intent == "reschedule":
        step.s["choice"] = "reschedule"
        if step.s["details"].get("preferred_slot") == state["visit"]["slot"]:
            step.s["details"]["preferred_slot"] = None

    return after_reply(svc, step, r)


def _start_reschedule(step: Step):
    step.s.update(choice="reschedule", stage="details", asked_again=False)
    step.tell("chose_reschedule")


def after_reply(svc: Services, step: Step, r, asked_before: bool = True) -> dict:
    if r.time_is_unclear:
        said = r.time_mentioned or step.s["reply"]
        return step.handoff(f"Unclear timing: '{said}' does not match one slot.")
    if r.question:
        step.s["question"] = r.question
        return step.go("faq_lookup")
    return continue_or_handoff(svc, step, asked_before)


def faq_lookup(svc: Services, state: CallState) -> dict:
    step, question = Step(state, "faq_lookup"), state["question"]
    try:
        result = svc.kb.ask(question, state["language"])
    except Exception as err:
        raise svc.model_error(err)
    step.s["faq"] = [*state.get("faq", []), {"question": question, **result}]
    step.s["question"] = None

    if not result["answerable"]:
        step.tell("unknown")
        return step.handoff(f"No answer in the FAQ or price list for: '{question}'")

    step.add("agent", result["answer"])
    if state["stage"] == "menu":
        step.s["follow_ups"] += 1
        if step.s["follow_ups"] > MAX_FOLLOW_UPS:
            return step.handoff("The conversation went on too long without a clear result.")
        step.tell("menu")
        return step.go("wait_for_customer", "menu")

    missing = [f for f in FIELDS if not step.s["details"].get(f)]
    if missing:  # a question does not use up the second attempt to collect details
        return ask_for_details(step, missing)
    return continue_or_handoff(svc, step)


# ---------------------------------------------------------------- 3. Decision agent

def decision_agent(svc: Services, state: CallState) -> dict:
    """Plain rules on purpose: scheduling must be predictable and explainable."""
    step = Step(state, "decision_agent")
    v, d, out, lang = state["visit"], state["details"], state["outcome"], state["language"]
    kind, filled = out["kind"], None
    booked = SLOTS[v["slot"]]
    svc.db.save_details(v["id"], d.get("appliance_problem"), d.get("landmark"))

    def log(action, reason, who=v["name"], **extra):
        doc = {"call_id": state["call_id"], "visit_id": v["id"], "customer": who, "action": action,
               "reason": reason, "sent_to_human": False, "priority": "normal", **extra}
        step.s["decisions"] = [*step.s.get("decisions", []), doc]
        return doc

    if kind == "move":
        slot = d["preferred_slot"]
        reason = f"Customer asked for {SLOTS[slot]} instead of {booked}, and a technician was free."
        moved = svc.db.move(v["id"], slot, reason)
        if moved:
            tech, filled = moved
            log("rescheduled", reason)
            step.tell("moved", slot=slot_label(slot, lang), tech=tech.split()[0])
        else:
            kind, out = "handoff", {"reason": f"{SLOTS[slot]} was just taken by someone else.", "urgent": False}

    if kind == "confirm":
        reason = f"Customer confirmed {booked} and gave the visit details."
        svc.db.keep(v["id"], "confirmed", "confirmed", reason)
        log("confirmed", reason)
        step.tell("confirmed", slot=slot_label(v["slot"], lang), tech=v["technician"].split()[0])
    elif kind == "cancel":
        filled = svc.db.cancel(v["id"])
        log("cancelled", f"Customer cancelled, so the {booked} slot was freed.")
        step.tell("cancelled")
    elif kind == "no_answer":
        reason = f"No answer after {MAX_CALL_ATTEMPTS} attempts; slot kept because we never cancel without consent."
        svc.db.keep(v["id"], "unconfirmed", "unconfirmed", reason)
        log("kept_unconfirmed", reason)
        step.add("system", "No answer again. The visit stays booked as unconfirmed.")
    elif kind == "opted_out":
        reason = "Customer asked not to be called; added to the do-not-call list and slot left unconfirmed."
        svc.db.keep(v["id"], "unconfirmed", "unconfirmed", reason)
        log("do_not_call", reason)
        step.tell("opted_out")
    elif kind == "handoff":
        svc.db.keep(v["id"], "on_hold", "on_hold", out["reason"])
        log("human_handoff", out["reason"], sent_to_human=True,
            priority="high" if out["urgent"] else "normal", details=d)
        step.tell("urgent" if out["urgent"] else "handoff")
        return step.go("human_handoff")

    if filled:
        log("waitlist_assigned", filled["reason"], who=filled["name"], waitlist_id=filled["waitlist_id"])
    save_decisions(svc, step)
    return step.go(END)


def human_handoff(svc: Services, state: CallState) -> dict:
    """Put a ticket with a short brief in the human team's queue."""
    step = Step(state, "human_handoff")
    ticket = dict(state["decisions"][-1])
    v = state["visit"]
    last = next((t["text"] for t in reversed(state["turns"]) if t["speaker"] == "customer"), "(no reply)")
    ticket["handoff"] = {
        "status": "open",
        "phone": v["phone"],
        "address": v["address"],
        "appliance": v["appliance"],
        "held_slot": SLOTS[v["slot"]],
        "last_customer_message": last,
        "next_action": "Call immediately and arrange the earliest safe visit." if ticket["priority"] == "high"
                       else "Contact the customer and settle the visit.",
    }
    step.s["decisions"] = [ticket]
    save_decisions(svc, step)
    return step.go(END)


def save_decisions(svc: Services, step: Step):
    for doc in step.s["decisions"]:
        svc.logs.save_decision(doc)
