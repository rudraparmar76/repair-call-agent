"""End-to-end tests against the real Postgres and Mongo test databases."""

import json
import threading

import psycopg
import pytest
from fastapi.testclient import TestClient
from langchain_core.embeddings import DeterministicFakeEmbedding

from repair_agent import rag
from repair_agent.config import ROOT, sandbox_settings
from repair_agent.db import Database
from repair_agent.offline import OfflineBrain
from repair_agent.report import check_case
from repair_agent.scenarios import DAY_SCRIPT, HAPPY_PATH, TEST_CASES
from repair_agent.schemas import ExtractedReply, FaqAnswer
from repair_agent.service import CallError, RepairService
from repair_agent.state import blank_reply
from repair_agent.web import create_app

SETTINGS = sandbox_settings(offline=True)
DETAILS = "The AC is not cooling. I live near City Mall."


@pytest.fixture(scope="module")
def service():
    s = RepairService(SETTINGS)
    yield s
    s.close()


@pytest.fixture
def svc(service):
    service.reset()
    service.svc.brain = service.brain
    return service


def action(call):
    return call["decisions"][0]["action"]


@pytest.mark.parametrize("case", TEST_CASES, ids=lambda c: f"case{c['id']}")
def test_assignment_cases(svc, case):
    call, saved, ok = check_case(svc, case)
    assert ok, (call["decisions"], saved)


def test_happy_path_saves_everywhere(svc):
    call = svc.run_script(1, HAPPY_PATH)
    assert action(call) == "confirmed"
    assert call["path"] == ["start_call", "calling_agent", "detail_agent", "faq_lookup", "decision_agent"]
    assert svc.db.visit(1)["landmark"] == "near Shiv Mandir"
    logs = svc.logs.db
    assert logs.call_transcripts.find_one({"call_id": call["call_id"]})["status"] == "completed"
    assert logs.extracted_details.count_documents({}) == 1
    assert logs.decision_logs.count_documents({}) == 1


def test_full_day(svc):
    results = [action(svc.run_script(v, r)) for v, r in DAY_SCRIPT.items()]
    assert results == ["confirmed", "cancelled", "confirmed", "rescheduled", "kept_unconfirmed",
                       "confirmed", "human_handoff", "human_handoff", "cancelled", "confirmed"]
    assert len(svc.db.schedule()) == 11  # one originally free slot stays empty
    assert [h["priority"] for h in svc.logs.human_cases()] == ["normal", "high"]


def test_database_rejects_double_booking(svc):
    v = svc.db.visit(1)
    with pytest.raises(psycopg.errors.UniqueViolation):
        svc.db.conn.execute(
            "INSERT INTO final_schedule (technician_id, visit_date, slot, customer_id, waitlist_id, appliance, status, reason) "
            "VALUES (%s, %s, %s, %s, 1, 'x', 'from_waitlist', 'x')",
            (v["technician_id"], v["visit_date"], v["slot"], v["customer_id"]))


def test_two_moves_racing_for_one_slot(svc):
    results = []

    def worker(visit_id):
        db = Database(SETTINGS.database_url)
        barrier.wait()
        results.append(db.move(visit_id, "13:00-15:00", "race"))
        db.close()

    barrier = threading.Barrier(2)
    threads = [threading.Thread(target=worker, args=(i,)) for i in (1, 2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(r is None for r in results) == [False, True]


def test_slot_taken_between_offer_and_acceptance(svc):
    call = svc.start(1)
    svc.reply(call["call_id"], "3")
    call = svc.reply(call["call_id"], DETAILS + " Move it to 11 am.")
    assert call["stage"] == "offer"
    svc.run_script(2, ["3", DETAILS + " 1 pm please."])  # someone else grabs it
    call = svc.reply(call["call_id"], "13:00-15:00")
    assert action(call) == "human_handoff"


def test_accepting_an_alternative(svc):
    call = svc.run_script(1, ["3", "11 am please.", "15:00-17:00", DETAILS])
    assert action(call) == "rescheduled"


def test_change_of_mind_without_clarity_goes_to_human(svc):
    call = svc.run_script(1, ["1", "Actually, I will not be home", "I don't know"])
    assert action(call) == "human_handoff"
    assert svc.db.visit(1)["status"] == "on_hold"


def test_change_of_mind_then_reschedule(svc):
    call = svc.run_script(1, ["1", "Actually, I will not be home", "3", DETAILS + " 3 pm works."])
    assert action(call) == "rescheduled"


def test_missing_details(svc):
    assert action(svc.run_script(1, ["1", "It is leaking.", "Next to the park"])) == "confirmed"
    assert action(svc.run_script(2, ["1", "It is leaking.", "hmm"])) == "human_handoff"


def test_spoken_choice_keeps_both_attempts(svc):
    call = svc.run_script(1, ["Please reschedule to 3 pm", "It is leaking.", "Next to the park"])
    assert action(call) == "rescheduled"


def test_rate_limit_is_retried(monkeypatch):
    from langchain_core.runnables import RunnableLambda
    from repair_agent import brain

    attempts = []

    def flaky(_):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("429. Please retry in 3.5s.")
        return "ok"

    monkeypatch.setattr(brain.time, "sleep", lambda s: None)
    assert brain._invoke(RunnableLambda(flaky), {}) == "ok"


def test_usage_cap_falls_back_to_rules():
    from repair_agent.brain import GeminiBrain
    brain = GeminiBrain(sandbox_settings(google_api_key="dummy", max_model_calls=1))
    assert brain.uses_embeddings
    brain._spend()
    assert brain.name == "offline-rules" and not brain.uses_embeddings
    kb = rag.KnowledgeBase(brain, SETTINGS)
    assert kb.ask("Is there a warranty?", "english")["source_id"] == "faq-warranty"


def test_faq_at_menu_returns_to_menu(svc):
    call = svc.run_script(1, ["Is there a warranty?", "2"])
    assert call["faq"][0]["source_id"] == "faq-warranty" and action(call) == "cancelled"


def test_hindi_and_opt_out_sticks(svc):
    call = svc.run_script(1, ["मुझे दोबारा फोन मत करना"])
    assert action(call) == "do_not_call" and "कॉल" in call["turns"][-1]["text"]
    again = svc.start(1)
    assert not again["waiting"] and again["decisions"] == []


def test_cannot_call_twice(svc):
    svc.run_script(1, ["2"])
    with pytest.raises(CallError):
        svc.start(1)


class BrokenBrain(OfflineBrain):
    def extract(self, reply, context):
        raise TimeoutError("model down")


class BlindBrain(OfflineBrain):
    """A model that misses everything."""
    def extract(self, reply, context):
        return blank_reply("english")


def test_model_outage_goes_to_human(svc):
    svc.svc.brain = BrokenBrain()
    assert action(svc.run_script(1, ["1", DETAILS])) == "human_handoff"
    assert action(svc.run_script(2, ["Do not call me again"])) == "do_not_call"


def test_guards_back_up_the_model(svc):
    svc.svc.brain = BlindBrain()
    assert svc.run_script(1, ["1", "There is a burning smell"])["decisions"][0]["priority"] == "high"
    assert action(svc.run_script(2, ["1", "Please don't call me again"])) == "do_not_call"


def test_rag_rejects_uncited_answers(svc, monkeypatch, tmp_path):
    class Inventive(OfflineBrain):
        uses_embeddings = True

        def answer(self, q, passages, language):
            return FaqAnswer(answerable=True, source_id="made-up", answer="Rs 5000")

    monkeypatch.setattr("langchain_google_genai.GoogleGenerativeAIEmbeddings",
                        lambda **kw: DeterministicFakeEmbedding(size=16))
    monkeypatch.setattr(rag, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "knowledge_base.json").write_text(json.dumps(svc.svc.kb.passages), encoding="utf-8")
    kb = rag.KnowledgeBase(Inventive(), SETTINGS)
    result = kb.ask("Do you fix chimneys?", "english")
    assert len(result["retrieved"]) == 3 and not result["answerable"]
    assert len(rag.KnowledgeBase(Inventive(), SETTINGS).retrieve("cached?")) == 3


def test_finetune_examples_match_schema():
    lines = (ROOT / "data" / "finetune_examples.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10
    for line in lines:
        ExtractedReply.model_validate_json(json.loads(line)["messages"][-1]["content"])


def test_web_api(svc):
    client = TestClient(create_app(SETTINGS))
    assert client.get("/").status_code == 200
    call = client.post("/api/calls", json={"visit_id": 1}).json()
    done = client.post(f"/api/calls/{call['call_id']}/reply", json={"text": "2"}).json()
    assert action(done) == "cancelled"
    assert client.post(f"/api/calls/{call['call_id']}/reply", json={"text": "1"}).status_code == 409
    saved = client.get("/api/visits/1/last-call").json()
    assert saved["decisions"][0]["action"] == "cancelled" and saved["turns"]
    assert client.get("/api/visits/2/last-call").status_code == 404
    assert len(client.post("/api/run-day").json()["overview"]["board"]) == 11
