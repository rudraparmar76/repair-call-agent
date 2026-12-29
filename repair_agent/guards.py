"""Fixed safety checks that run on top of the model.

A missed fire risk or opt-out is costly, so obvious phrases count even if the model misses them.
"""

import re

from .schemas import ExtractedReply

SAFETY_PATTERNS = {
    "burning smell": r"burn(ing|t)|jaln[ea]|jal[ia] (hua|hui)|जलने|जली हुई|जला हुआ|जल रही",
    "smoke": r"smok|dhua|धुआ|धुँआ|धुंआ",
    "sparks": r"spark|chingari|चिंगारी",
    "fire": r"\bfire\b|flames|\baag\b|आग(\s|$)",
    "electric shock": r"shock|current laga|current aa|करंट|झटका",
    "short circuit": r"short.?circuit|शॉर्ट सर्किट",
    "gas leak": r"gas leak|gas ki (smell|badbu)|गैस.*(लीक|गंध|बदबू)|smell of gas",
}

OPT_OUT = re.compile(
    r"(do not|don'?t|dont|never|stop) (ever )?(call|phon|contact|ring)"
    r"|remove my number|(take|put) me off|unsubscribe"
    r"|(call|phone|fon|कॉल|फोन|फ़ोन)\s*(mat|na|nahi|नहीं|मत|न)\s*(kar|कर)"
    r"|(mat|मत)\s*(karo|kijiye|karna|करो|कीजिए|करना)?\s*(call|phone|कॉल|फोन|फ़ोन)",
    re.IGNORECASE,
)

VAGUE = re.compile(
    r"\b(maybe|perhaps|probably|sometime|some time|whenever|shayad|shaayad|kabhi bhi)\b|शायद|कभी भी",
    re.IGNORECASE,
)


def detect_language(text: str) -> str:
    if re.search(r"[ऀ-ॿ]", text):
        return "hindi"
    if re.search(r"\b(hai|nahi|nahin|kar|karo|mera|meri|ghar|paas|subah|baje|kal|hoga|hoon|raha|rahi|mat)\b",
                 text, re.IGNORECASE):
        return "hinglish"
    return "english"


def apply_guards(reply: ExtractedReply, text: str) -> ExtractedReply:
    update = {}
    if OPT_OUT.search(text.replace("’", "'")):
        update["intent"] = "do_not_call"

    if not reply.is_urgent:
        for hazard, pattern in SAFETY_PATTERNS.items():
            if re.search(pattern, text, re.IGNORECASE):
                update |= {"is_urgent": True, "urgency_reason": f"Possible {hazard} reported"}
                break

    # Keep the time fields consistent with each other.
    # Only the clause that talks about time matters here.
    clauses = re.split(r"[.,;।!?]", reply.time_mentioned or "")
    vague = any(VAGUE.search(c) for c in clauses) or (
        reply.preferred_slot is not None
        and any(VAGUE.search(c) and re.search(r"lunch|morning|afternoon|evening|\d|subah|dopahar|सुबह|दोपहर", c, re.I)
                for c in re.split(r"[.;।!?]", text)))
    if vague or reply.time_is_unclear:
        update |= {"time_is_unclear": True, "preferred_slot": None}
    return reply.model_copy(update=update)
