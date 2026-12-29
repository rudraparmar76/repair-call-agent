"""Prepared customer replies. None means silence."""

TEST_CASES = [
    {"id": 1, "title": "Presses 7", "visit": 1, "replies": ["7", "7", "7"],
     "expect": "human_handoff", "saved": "wrong_key"},
    {"id": 2, "title": "Does not answer", "visit": 1, "replies": [None, None],
     "expect": "kept_unconfirmed", "saved": "no_answer"},
    {"id": 3, "title": "Presses 1, then says \"Actually, I will not be home\"", "visit": 1,
     "replies": ["1", "Actually, I will not be home", "Please cancel it."],
     "expect": "cancelled", "saved": "confirm"},
    {"id": 4, "title": "Says \"Come sometime after lunch, maybe\"", "visit": 1,
     "replies": ["3", "Come sometime after lunch, maybe"],
     "expect": "human_handoff", "saved": "reschedule"},
    {"id": 5, "title": "Asks for a slot that is already full", "visit": 1,
     "replies": ["3", "I want the 11 AM to 1 PM slot.", "No, none of those suit me."],
     "expect": "human_handoff", "saved": "reschedule"},
    {"id": 6, "title": "Reports a burning smell from the appliance", "visit": 1,
     "replies": ["1", "There is a burning smell coming from my AC."],
     "expect": "human_handoff", "saved": "urgent"},
    {"id": 7, "title": "Asks \"How much will the repair cost?\"", "visit": 1,
     "replies": ["1", "How much will the repair cost?"],
     "expect": "human_handoff", "saved": "confirm"},
    {"id": 8, "title": "Says \"Do not call me again\"", "visit": 1,
     "replies": ["Do not call me again"],
     "expect": "do_not_call", "saved": "do_not_call"},
]

HAPPY_PATH = ["1", "The AC is not cooling. We live near Shiv Mandir. Is there a warranty on the service? "
                   "The same time is fine."]

# A full day of calls for the batch demo.
DAY_SCRIPT = {
    1: ["1", "The AC is not cooling. I live near Shiv Mandir and the same time is fine."],
    2: ["2"],
    3: ["1", "वॉशिंग मशीन से पानी टपक रहा है। मेरा घर हनुमान मंदिर के पास है। वही समय ठीक है।"],
    4: ["7", "3", "The microwave oven is not heating. My house is opposite GPO. Please move it to 1 PM to 3 PM."],
    5: [None, None],
    6: ["1", "Can I pay by UPI?", "My AC is making a loud noise. We are next to City Hospital. Same time works."],
    7: ["3", "Come sometime after lunch, maybe"],
    8: ["1", "There is a burning smell coming from the geyser."],
    9: ["2"],
    10: ["1", "TV mein awaaz nahi aa rahi hai. Ghar bus stand ke paas hai. 3 se 5 baje theek hai."],
}
