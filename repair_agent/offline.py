"""Keyword fallback used when no Gemini key is set, and in automated tests.

It understands common phrases only. Real conversations need Gemini.
"""

import re

from .guards import SAFETY_PATTERNS, VAGUE, detect_language
from .schemas import ExtractedReply, FaqAnswer


def _has(pattern, text):
    return re.search(pattern, text, re.IGNORECASE) is not None


INTENTS = [
    ("do_not_call", r"(do not|don't|never|stop) call|call mat|phone mat|(कॉल|फोन|फ़ोन) (मत|न)"),
    ("talk_to_human", r"(talk|speak) to (a )?(human|person|agent|someone)|insaan se|किसी (इंसान|व्यक्ति)"),
    ("cancel", r"cancel|रद्द|कैंसल"),
    ("reschedule", r"reschedul|\bmove\b|change (the )?time|samay badal|time badal|समय बदल"),
    ("unavailable", r"(not|won't|wont) be (at )?home|(not|won't) be available|ghar (par|pe) nahi|घर (पर|पे) नहीं"),
]

SLOT_PATTERNS = [
    ("09:00-11:00", r"\b(9|10)(:00)?\s*(am|a\.m|to|-|–|se|baje|बजे|से)"),
    ("11:00-13:00", r"\b11(:00)?\s*(am|a\.m|to|-|–|se|baje|बजे|से)|\b12\s*(pm|noon|baje|बजे)|\bnoon\b"),
    ("13:00-15:00", r"\b1[34](:00)?\s*(to|-|–)|\b[12](:00)?\s*(pm|p\.m|to|se|baje|बजे|से)"),
    ("15:00-17:00", r"\b1[56](:00)?\s*(to|-|–)|\b[34](:00)?\s*(pm|p\.m|to|-|se|baje|बजे|से)"),
]
SAME_TIME = r"same time|booked time|that time|wahi (time|samay)|वही समय|उसी समय"
TIME_WORDS = r"\d\s*(am|pm|a\.m|p\.m|baje|बजे)|\b(morning|afternoon|evening|night|lunch|noon|weekend|next week|subah|dopahar|shaam|whenever|anytime)\b|सुबह|दोपहर|शाम|रात|कभी भी"
QUESTION = r"\?\s*$|^(how|what|when|can i|do you|is there|kya)\b"
LANDMARK = r"\b(near|opposite|behind|next to|beside|in front of)\s+(?:the\s+)?([A-Za-z0-9' ]+?)(?=\s+(?:and|at|around|please)\b|$)"
LANDMARK_HI = r"(?:घर|मेरा घर)?\s*([ऀ-ॿ ]+?)\s+के\s+(पास|पीछे|सामने)|([A-Za-z ]+?)\s+ke\s+(paas|peeche|saamne|samne)"
PROBLEM = (r"not |n't|leak|noise|noisy|broken|trip|dripping|dead|stopped|problem|issue|fault"
           r"|nahi|kharab|tapak|awaaz|नहीं|खराब|टपक|आवाज|आवाज़|ठंडा|लीक")

FAQ_KEYWORDS = {
    "price-visit": r"visit (charge|fee|cost)|inspection",
    "price-ac-service": r"ac servic|servicing",
    "price-purifier-filter": r"filter",
    "price-install": r"install|mount",
    "faq-warranty": r"warrant|guarantee",
    "faq-payment": r"\bpay\b|payment|upi|cash|card",
    "faq-cancel": r"cancel|reschedul",
    "faq-hours": r"hours|timing|sunday|open",
    "faq-prepare": r"prepare",
    "faq-identify": r"identify|recogni[sz]e|\bid\b",
}


def _time(clause, context):
    """Return (slot, mentioned, unclear)."""
    if VAGUE.search(clause) and (_has(TIME_WORDS, clause) or _has("sometime|whenever|kabhi|कभी", clause)):
        return None, clause, True
    if _has(SAME_TIME, clause):
        return context["booked_slot"], clause, False
    for slot, pattern in SLOT_PATTERNS:
        if _has(pattern, clause):
            return slot, clause, False
    booked = context["booked_slot"]
    if _has(r"morning|subah|सुबह", clause) and booked < "13":
        return booked, clause, False
    if _has(r"afternoon|dopahar|दोपहर", clause) and booked >= "13":
        return booked, clause, False
    if _has(TIME_WORDS, clause):
        return None, clause, True
    return None, None, False


class OfflineBrain:
    name = "offline-rules"
    uses_embeddings = False

    def extract(self, reply, context):
        out = dict(language=detect_language(reply), intent="unclear", appliance_problem=None, landmark=None,
                   preferred_slot=None, time_mentioned=None, time_is_unclear=False, is_urgent=False,
                   urgency_reason=None, question=None)
        asked = context.get("asked", "").lower()
        clauses = [c.strip(" ,") for c in re.findall(r"[^.।?!]+[.।?!]?", reply) if c.strip(" ,.।")]
        statements = []
        for c in clauses:
            c = c.rstrip(".।")
            if _has(QUESTION, c):
                out["question"] = c
                continue
            statements.append(c)
            slot, said, unclear = _time(c, context)
            if said:
                out.update(preferred_slot=slot, time_mentioned=said, time_is_unclear=unclear)
            m, mh = re.search(LANDMARK, c, re.IGNORECASE), re.search(LANDMARK_HI, c, re.IGNORECASE)
            if m:
                out["landmark"] = m.group(0).strip()
            elif mh:
                place = re.sub(r"^\s*((मेरा |mera )?(घर|ghar)\s+)", "", mh.group(0).strip(), flags=re.IGNORECASE)
                out["landmark"] = place
            hazard = next((h for h, p in SAFETY_PATTERNS.items() if _has(p, c)), None)
            if hazard:
                out.update(is_urgent=True, urgency_reason=f"Possible {hazard} reported")
            if (hazard or _has(PROBLEM, c)) and not any(_has(p, c) for _, p in INTENTS[:2] + INTENTS[4:]) \
                    and not _has("none of those", c) and not out["appliance_problem"]:
                out["appliance_problem"] = re.split(r"\s+and\s+the same time|\s+(?:we live|i live)\b", c)[0].strip(" ,")

        text = " . ".join(statements)
        intent = next((name for name, p in INTENTS if _has(p, text)), None)
        if out["is_urgent"] and intent == "unavailable":
            intent = None
        found = any(out[k] for k in ("appliance_problem", "landmark", "time_mentioned"))
        if not (intent or found or out["question"]):
            if _has(r"^(yes|yeah|confirm|ok|okay|haan|sure)\b|^हाँ|^हां", text):
                intent = "confirm"
            elif len(text) < 6 or _has("know|pata nahi|पता नहीं", text):
                pass
            elif asked.startswith(("please tell me what is wrong", "कृपया बताइए: उपकरण")) and "landmark" not in asked:
                out["appliance_problem"], found = text, True
            elif asked.startswith(("please tell me a landmark", "कृपया बताइए: घर")):
                out["landmark"], found = text, True
        out["intent"] = intent or ("give_details" if found else "question" if out["question"] else "unclear")
        return ExtractedReply(**out)

    def keyword_search(self, question, passages):
        return [p for p in passages if _has(FAQ_KEYWORDS[p["id"]], question)]

    def answer(self, question, passages, language):
        return FaqAnswer(answerable=True, source_id=passages[0]["id"], answer=passages[0]["text"])
