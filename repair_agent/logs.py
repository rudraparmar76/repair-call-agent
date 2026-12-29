"""MongoDB access for transcripts, extracted JSON and decision logs."""

from datetime import datetime, timezone

from pymongo import MongoClient

# The demo query: every case that was sent to a human.
HUMAN_HANDOFF_QUERY = {"sent_to_human": True}


def _now():
    return datetime.now(timezone.utc)


class LogStore:
    def __init__(self, url: str, name: str):
        self.client = MongoClient(url, serverSelectionTimeoutMS=5000, tz_aware=True)
        self.client.admin.command("ping")
        self.db = self.client[name]
        self.db.decision_logs.create_index("sent_to_human")

    def close(self):
        self.client.close()

    def reset(self):
        for name in ("call_transcripts", "extracted_details", "decision_logs"):
            self.db[name].delete_many({})

    def save_transcript(self, call_id, visit, turns, status):
        self.db.call_transcripts.update_one(
            {"call_id": call_id},
            {"$set": {"visit_id": visit["id"], "customer": visit["name"], "turns": turns,
                      "status": status, "updated_at": _now()}},
            upsert=True,
        )

    def save_extraction(self, call_id, visit_id, raw_text, extracted, engine):
        self.db.extracted_details.insert_one(
            {"call_id": call_id, "visit_id": visit_id, "raw_text": raw_text,
             "extracted": extracted, "engine": engine, "created_at": _now()}
        )

    def save_decision(self, doc: dict):
        self.db.decision_logs.insert_one({**doc, "created_at": _now()})

    def decisions(self):
        return list(self.db.decision_logs.find({}, {"_id": 0}).sort("created_at", 1))

    def human_cases(self):
        return list(self.db.decision_logs.find(HUMAN_HANDOFF_QUERY, {"_id": 0}))

    def last_call(self, visit_id: int):
        """The most recent saved call for one visit, with its decisions."""
        doc = self.db.call_transcripts.find_one({"visit_id": visit_id}, {"_id": 0}, sort=[("updated_at", -1)])
        if doc is None:
            return None
        decisions = list(self.db.decision_logs.find({"call_id": doc["call_id"]}, {"_id": 0}))
        return {"call_id": doc["call_id"], "turns": doc["turns"], "status": doc["status"], "decisions": decisions}
