"""The two things we need a language model for: understanding replies and answering questions."""

import re
import time
from typing import Protocol

from .config import Settings
from .messages import lang_key
from .prompts import ANSWER_LANGUAGE, EXTRACT_PROMPT, FAQ_PROMPT
from .schemas import ExtractedReply, FaqAnswer


class Brain(Protocol):
    name: str
    uses_embeddings: bool

    def extract(self, reply: str, context: dict) -> ExtractedReply: ...
    def answer(self, question: str, passages: list[dict], language: str) -> FaqAnswer: ...


class GeminiBrain:
    """LangChain chains: prompt -> Gemini with structured output."""

    @property
    def _capped(self) -> bool:
        return self._calls_left is not None and self._calls_left <= 0

    @property
    def name(self) -> str:
        return self._fallback.name if self._capped else self._model

    @property
    def uses_embeddings(self) -> bool:
        return not self._capped

    def keyword_search(self, question, passages):
        return self._fallback.keyword_search(question, passages)

    def _spend(self):
        if self._calls_left is not None:
            self._calls_left -= 1

    def __init__(self, settings: Settings):
        from langchain.chat_models import init_chat_model
        from .offline import OfflineBrain

        self._model = settings.model
        self._calls_left = settings.max_model_calls or None
        self._fallback = OfflineBrain()
        llm = init_chat_model(
            settings.model,
            model_provider="google_genai",
            api_key=settings.google_api_key,
            max_retries=2,
            timeout=45,
        )
        self._extract = (EXTRACT_PROMPT | llm.with_structured_output(ExtractedReply)).with_config(
            run_name="extract_reply")
        self._answer = (FAQ_PROMPT | llm.with_structured_output(FaqAnswer)).with_config(run_name="answer_faq")

    def extract(self, reply: str, context: dict) -> ExtractedReply:
        if self._capped:
            return self._fallback.extract(reply, context)
        self._spend()
        return _invoke(self._extract, {**context, "offered": context.get("offered") or "none", "reply": reply})

    def answer(self, question: str, passages: list[dict], language: str) -> FaqAnswer:
        if self._capped:  # passages came from keyword search
            return self._fallback.answer(question, passages, language)
        self._spend()
        context = "\n".join(f"[{p['id']}] {p['topic']}: {p['text']}" for p in passages)
        return _invoke(self._answer, {"question": question, "context": context,
                                      "language": ANSWER_LANGUAGE[lang_key(language)]})


def _invoke(chain, inputs: dict, retries: int = 2):
    """Call the model. If the per-minute limit is hit, wait as long as Google asks and try again."""
    try:
        result = chain.invoke(inputs)
    except Exception as err:
        wait = re.search(r"retry in ([\d.]+)", str(err))
        if not retries or not wait or "PerDay" in str(err):
            raise
        seconds = min(float(wait.group(1).rstrip(".")) + 1, 60)
        print(f"[rate limit] waiting {seconds:.0f}s")
        time.sleep(seconds)
        return _invoke(chain, inputs, retries - 1)
    if result is None:
        raise ValueError("The model returned no structured output.")
    return result


def get_brain(settings: Settings) -> Brain:
    if settings.use_gemini:
        return GeminiBrain(settings)
    from .offline import OfflineBrain
    return OfflineBrain()
