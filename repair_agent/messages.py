"""Everything the agent says, in English and Hindi."""

from .config import SLOTS

HINDI_SLOTS = {
    "09:00-11:00": "सुबह 9 से 11 बजे",
    "11:00-13:00": "सुबह 11 से दोपहर 1 बजे",
    "13:00-15:00": "दोपहर 1 से 3 बजे",
    "15:00-17:00": "दोपहर 3 से 5 बजे",
}

FIELD_NAMES = {
    "english": {"appliance_problem": "what is wrong with your appliance",
                "landmark": "a landmark near your home",
                "preferred_slot": "which time slot suits you (" + ", ".join(SLOTS.values()) + ")"},
    "hindi": {"appliance_problem": "उपकरण में क्या समस्या है",
              "landmark": "घर के पास कोई लैंडमार्क",
              "preferred_slot": "कौन सा समय ठीक रहेगा (" + ", ".join(HINDI_SLOTS.values()) + ")"},
}

MESSAGES = {
    "greeting": ("Hello {name}, this is Ghar Repair about your {appliance} visit tomorrow, {slot}. "
                 "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
                 "नमस्ते {name}, कल {slot} की आपकी मरम्मत विज़िट के लिए कॉल किया है। "
                 "पुष्टि के लिए 1, रद्द करने के लिए 2, समय बदलने के लिए 3 दबाएँ।"),
    "menu": ("Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
             "पुष्टि के लिए 1, रद्द करने के लिए 2, समय बदलने के लिए 3 दबाएँ।"),
    "wrong_key": ("Sorry, {key} is not a valid option.", "माफ़ कीजिए, {key} सही विकल्प नहीं है।"),
    "chose_confirm": ("Thank you for confirming.", "पुष्टि करने के लिए धन्यवाद।"),
    "chose_reschedule": ("Sure, we can help you move the visit.", "ज़रूर, हम समय बदलने में मदद करेंगे।"),
    "confirm_time": ("whether {slot} tomorrow still suits you", "क्या कल {slot} का समय ठीक है"),
    "ask": ("Please tell me {fields}.", "कृपया बताइए: {fields}।"),
    "clarify": ("Understood, I won't book that visit as it is. Would you like to cancel it (press 2) or reschedule (press 3)?",
                "ठीक है, यह विज़िट अभी रोक दी गई है। रद्द करने के लिए 2 या समय बदलने के लिए 3 दबाएँ, या बोलकर बताएँ।"),
    "offer": ("Sorry, {slot} is fully booked. These slots are free: {free}. Would one of them work?",
              "माफ़ कीजिए, {slot} का समय पूरा भर चुका है। ये समय खाली हैं: {free}। क्या इनमें से कोई चलेगा?"),
    "safety": ("For your safety, switch off and unplug the appliance now if it is safe to do so, and do not use it. "
               "If there is fire or heavy smoke, leave the home and call 112.",
               "सुरक्षा के लिए, अगर सुरक्षित हो तो उपकरण बंद करके प्लग निकाल दें और उसका इस्तेमाल न करें। "
               "आग या तेज़ धुआँ हो तो घर से बाहर निकलें और 112 पर कॉल करें।"),
    "unknown": ("I'm sorry, I don't have that information.", "माफ़ कीजिए, मेरे पास यह जानकारी नहीं है।"),
    "confirmed": ("All set. {tech} will visit you tomorrow, {slot}.", "सब तय है। {tech} कल {slot} आपके यहाँ आएँगे।"),
    "moved": ("Your visit is moved to tomorrow, {slot}, with {tech}.", "आपकी विज़िट कल {slot} कर दी गई है। {tech} आएँगे।"),
    "cancelled": ("Your visit for tomorrow has been cancelled. Have a good day.",
                  "कल की आपकी विज़िट रद्द कर दी गई है। आपका दिन शुभ हो।"),
    "opted_out": ("Understood. We will not call you again. Sorry for the trouble.",
                  "समझ गए। हम आपको दोबारा कॉल नहीं करेंगे। परेशानी के लिए क्षमा करें।"),
    "urgent": ("I am alerting a senior team member right now. They will call you shortly.",
               "मैं अभी हमारी टीम के वरिष्ठ सदस्य को सूचना दे रहा हूँ। वे जल्द ही आपको कॉल करेंगे।"),
    "handoff": ("I am passing this to a member of our team, who will contact you soon.",
                "मैं यह बात हमारी टीम के एक सदस्य को भेज रहा हूँ। वे जल्द ही आपसे संपर्क करेंगे।"),
}


def lang_key(language: str) -> str:
    return "hindi" if language in ("hindi", "hinglish") else "english"


def say(message: str, language: str = "english", **values) -> str:
    english, hindi = MESSAGES[message]
    return (hindi if lang_key(language) == "hindi" else english).format(**values)


def slot_label(slot: str, language: str = "english") -> str:
    return (HINDI_SLOTS if lang_key(language) == "hindi" else SLOTS)[slot]


def field_list(fields: list[str], language: str, booked: str | None = None) -> str:
    """`booked` is given when confirming, so the customer can simply keep that time."""
    key = lang_key(language)
    names = dict(FIELD_NAMES[key])
    if booked:
        names["preferred_slot"] = say("confirm_time", language, slot=slot_label(booked, language))
    names = [names[f] for f in fields]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + (" और " if key == "hindi" else " and ") + names[-1]
