"""Retrieval-augmented answers from the FAQ and price list."""

import hashlib
import json
import re

from langchain_core.documents import Document
from langchain_core.vectorstores import InMemoryVectorStore
from langsmith import traceable

from .config import ROOT

UNKNOWN_WORDS = re.compile(r"\b(repair|repairs|fixing|fix|total|estimate|bill)\b", re.IGNORECASE)
COST_WORDS = re.compile(r"cost|price|charge|how much|pay|fee", re.IGNORECASE)


def load_passages() -> list[dict]:
    return json.loads((ROOT / "data" / "knowledge_base.json").read_text(encoding="utf-8"))


def is_open_ended_repair_cost(question: str) -> bool:
    """The total repair price is never known before inspection, so we refuse to guess it."""
    specific = re.search(r"visit|inspection|warrant|servic|filter|cancel|reschedul|method|upi|cash|card|how (can|do) i pay",
                         question, re.IGNORECASE)
    return bool(UNKNOWN_WORDS.search(question) and COST_WORDS.search(question) and not specific)


class KnowledgeBase:
    TOP_K = 3

    def __init__(self, brain, settings):
        self.brain = brain
        self.settings = settings
        self.passages = load_passages()
        self.by_id = {p["id"]: p for p in self.passages}
        self._store = None

    def _vector_store(self) -> InMemoryVectorStore:
        if self._store is None:
            from langchain_google_genai import GoogleGenerativeAIEmbeddings

            emb = GoogleGenerativeAIEmbeddings(
                model=self.settings.embedding_model, google_api_key=self.settings.google_api_key)
            key = hashlib.sha1((self.settings.embedding_model + json.dumps(self.passages)).encode()).hexdigest()[:12]
            cache = ROOT / ".cache" / f"faq-{key}.json"  # embed the FAQ only once
            if cache.exists():
                self._store = InMemoryVectorStore.load(str(cache), emb)
            else:
                store = InMemoryVectorStore(emb)
                store.add_documents([
                    Document(page_content=f"{p['topic']}: {p['text']}", metadata={"id": p["id"]})
                    for p in self.passages
                ])
                cache.parent.mkdir(exist_ok=True)
                store.dump(str(cache))
                self._store = store
        return self._store

    def retrieve(self, question: str) -> list[dict]:
        if self.brain.uses_embeddings:
            docs = self._vector_store().similarity_search(question, k=self.TOP_K)
            return [self.by_id[d.metadata["id"]] for d in docs]
        return self.brain.keyword_search(question, self.passages)[: self.TOP_K]

    @traceable(name="faq_rag", process_inputs=lambda i: {k: v for k, v in i.items() if k != "self"})
    def ask(self, question: str, language: str) -> dict:
        passages = self.retrieve(question)
        retrieved = [p["id"] for p in passages]
        unknown = {"answerable": False, "answer": None, "source_id": None, "retrieved": retrieved}
        if not passages or is_open_ended_repair_cost(question):
            return unknown
        result = self.brain.answer(question, passages, language)
        # Only trust an answer that cites a passage we actually retrieved.
        if not result.answerable or not result.answer or result.source_id not in retrieved:
            return unknown
        return {"answerable": True, "answer": result.answer, "source_id": result.source_id, "retrieved": retrieved}
