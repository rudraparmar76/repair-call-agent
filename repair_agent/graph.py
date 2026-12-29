"""LangGraph wiring: one run of this graph is one customer call."""

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from . import agents
from .state import CallState, ModelFailed, Services, Step


def wait_for_customer(state: CallState) -> dict:
    """Pause the graph until the customer presses a key or replies."""
    answer = interrupt({"stage": state["stage"]})
    text = (answer.get("text") or "").strip() or None
    turn = {"speaker": "customer", "text": text} if text else {"speaker": "system", "text": "(silence)"}
    target = "calling_agent" if state["stage"] == "menu" else "detail_agent"
    return {"reply": text, "turns": [*state["turns"], turn], "next": target}


def route(state: CallState) -> str:
    return state["next"]


def build_graph(svc: Services):
    def node(fn):
        def run(state: CallState) -> dict:
            try:
                return fn(svc, state)
            except ModelFailed as err:
                # A model outage must not drop the customer: a person takes over.
                print(f"[model error] {err}")
                step = Step(state, fn.__name__)
                return step.handoff("The AI model was unavailable, so a person needs to finish this call.")
        return run

    g = StateGraph(CallState)
    g.add_node("start_call", node(agents.start_call))
    g.add_node("wait_for_customer", wait_for_customer)
    g.add_node("calling_agent", node(agents.calling_agent))
    g.add_node("detail_agent", node(agents.detail_agent))
    g.add_node("faq_lookup", node(agents.faq_lookup))
    g.add_node("decision_agent", node(agents.decision_agent))
    g.add_node("human_handoff", lambda s: agents.human_handoff(svc, s))

    g.add_edge(START, "start_call")
    g.add_conditional_edges("start_call", route, ["wait_for_customer", END])
    g.add_conditional_edges("wait_for_customer", route, ["calling_agent", "detail_agent"])
    for name in ("calling_agent", "detail_agent"):
        g.add_conditional_edges(name, route, ["wait_for_customer", "faq_lookup", "decision_agent"])
    g.add_conditional_edges("faq_lookup", route, ["wait_for_customer", "decision_agent"])
    g.add_conditional_edges("decision_agent", route, ["human_handoff", END])
    g.add_edge("human_handoff", END)

    return g.compile(checkpointer=InMemorySaver(), name="repair_call")
