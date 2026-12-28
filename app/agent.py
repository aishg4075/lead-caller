"""One call: the model proposes each turn, and this code decides what counts.

The model fills a JSON object with the caller's intent, any new details (each
with a quote from the caller) and a reply. The checks below then drop details
the caller never said, block bookings that are missing information, and
replace replies that state a number that is not in the fact sheet. A booking
always includes the fee, even if the model forgot to say it.
"""

import re
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Literal, get_args

from pydantic import BaseModel

from . import config, providers

SLOTS = {
    "goal": "why they want the course",
    "status": "student, working, or between jobs",
    "start": "when they want to begin",
    "budget": "what they can spend",
    "callback_time": "day and time for a counsellor to call",
}
QUESTIONS = {
    "goal": ("What do you want to do with this course?", "आप यह course क्यों करना चाहते हैं?"),
    "status": ("Are you studying or working right now?", "आप अभी पढ़ाई कर रहे हैं या job?"),
    "start": ("When would you like to start?", "आप कब से start करना चाहेंगे?"),
    "budget": ("What budget do you have in mind?", "आपका budget कितना है?"),
    "callback_time": ("Which day and time should our counsellor call you?",
                      "हमारे counsellor आपको किस दिन और कितने बजे call करें?"),
}
Slot = Literal["goal", "status", "start", "budget", "callback_time"]
assert get_args(Slot) == tuple(SLOTS)

FACTS = """- Course: 16-week online data analytics course for beginners, taught in Hindi and English.
- Classes: weekday evenings 8 pm to 9:30 pm, recorded. About 6 hours of work a week.
- Fee: 24000 rupees in total, or 6 instalments of 4000 rupees.
- Topics: Excel, SQL, Python, Power BI and 3 projects.
- There is no job guarantee. There is help with resumes and mock interviews.
- Refund: full refund within 7 days of the first class."""

OPENING = ("Namaste! I am Asha, an AI assistant calling from Saral Skills about the data analytics "
           "course you asked about. Is this a good time? Hindi ya English, jo aapko theek lage.")
GOODBYES = {
    "opted_out": ("Sorry for the trouble. We will not call you again. Goodbye.",
                  "माफ़ कीजिए, अब हम आपको call नहीं करेंगे। नमस्ते।"),
    "wrong_number": ("Sorry, I have the wrong number. Goodbye.", "माफ़ कीजिए, गलत number लग गया। नमस्ते।"),
    "no_response": ("I cannot hear you, so I will end the call here. Goodbye.",
                    "आपकी आवाज़ नहीं आ रही, इसलिए मैं call यहीं रख रही हूँ। नमस्ते।"),
    "handoff": ("I will ask a person from our team to call you. Thank you, goodbye.",
                "हमारी team से कोई आपको call करेगा। धन्यवाद, नमस्ते।"),
}
FEE_NOTE = ("The fee is 24,000 rupees, or 6 instalments of 4,000.",
            "इसकी fee 24,000 रुपये है, या 4,000 की 6 किस्तें।")
CONFIRM_LATER = ("Our counsellor will confirm that for you.", "यह हमारे counsellor confirm करके बताएँगे।")
OPT_OUT = re.compile(
    r"(do not|don'?t|stop|never) (ever )?call|remove (me|my number)|(call|phone) (mat|na) kar"
    r"|(call|कॉल|फोन|फ़ोन) (mat|मत|ना)|dobara (call|phone) mat", re.I)
MAX_TURNS = 16


class SlotUpdate(BaseModel):
    name: Slot
    quote: str
    value: str


class Turn(BaseModel):
    # Order matters: the model writes the evidence before it writes the reply.
    intent: Literal["answer", "question", "objection", "not_interested", "wrong_number",
                    "wants_human", "opt_out", "unclear"]
    slots: list[SlotUpdate]
    action: Literal["continue", "book", "end_not_interested", "end_wrong_number", "handoff"]
    asking: Literal["goal", "status", "start", "budget", "callback_time", "none"]
    reply: str


def _schema() -> dict:
    schema = Turn.model_json_schema()
    for obj in (schema, schema["$defs"]["SlotUpdate"]):
        obj["additionalProperties"] = False
        obj.pop("title")
        for prop in obj["properties"].values():
            prop.pop("title", None)
    return schema


SCHEMA = _schema()


def _words(text: str) -> str:
    """Lowercase words only. Skips the Hindi full stops (U+0964 and U+0965)."""
    text = unicodedata.normalize("NFC", text.lower())
    return " ".join(re.findall(r"[\w\u0900-\u0963\u0966-\u097F]+", text))


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d{3,}", re.sub(r"(?<=\d),(?=\d)", "", text)))


@dataclass
class Call:
    prompt_version: str = config.PROMPT_VERSION
    slots: dict[str, str] = field(default_factory=dict)
    history: list[dict] = field(default_factory=list)
    outcome: str | None = None
    asking: str = "none"
    silences: int = 0
    turns: int = 0
    guards: list[str] = field(default_factory=list)
    latencies: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        path = config.ROOT / "prompts" / f"{self.prompt_version}.md"
        self.template = path.read_text()
        self.history.append({"role": "assistant", "content": OPENING})

    def missing(self) -> list[str]:
        return [s for s in SLOTS if s not in self.slots]

    def fee_said(self) -> bool:
        return any("24000" in m["content"].replace(",", "") for m in self.history if m["role"] == "assistant")

    def _system(self) -> str:
        known = "\n".join(f"- {k}: {v}" for k, v in self.slots.items()) or "- nothing yet"
        missing = "\n".join(f"- {s}: {SLOTS[s]}" for s in self.missing()) or "- nothing, you can book"
        return (self.template.replace("{{facts}}", FACTS)
                .replace("{{known}}", known).replace("{{missing}}", missing)
                .replace("{{language}}", ("English", "Hindi")[self.speaks_hindi()])
                .replace("{{fee_said}}", "yes" if self.fee_said() else "no"))

    def _finish(self, outcome: str, reply: str | None = None) -> str:
        self.outcome, self.asking = outcome, "none"
        reply = reply or self._in_callers_language(GOODBYES[outcome])
        self.history.append({"role": "assistant", "content": reply})
        return reply

    def _in_callers_language(self, pair: tuple[str, str]) -> str:
        return pair[self.speaks_hindi()]

    def speaks_hindi(self) -> bool:
        """Mixed Hindi and English counts as Hindi. A short reply such as "Next
        month" does not change the language, but a full English sentence does."""
        hindi = False
        for m in self.history:
            if m["role"] == "user":
                if providers.is_hindi(m["content"]):
                    hindi = True
                elif providers.is_english(m["content"]):
                    hindi = False
        return hindi

    def _ask_missing(self) -> str:
        """Ask the next question in fixed words, in the caller's language."""
        self.asking = self.missing()[0]
        return self._in_callers_language(QUESTIONS[self.asking])

    def _caller_text(self) -> str:
        return _words(" . ".join(m["content"] for m in self.history if m["role"] == "user"))

    def respond(self, text: str) -> str:
        """Take what the caller said ('' means silence) and return the reply."""
        if self.outcome:
            raise ValueError("this call has ended")
        self.turns += 1
        text = text.strip()
        if not text:
            self.silences += 1
            if self.silences >= 2:
                return self._finish("no_response")
            reply = "Hello, are you there? Aap sun pa rahe hain?"
            self.history.append({"role": "assistant", "content": reply})
            return reply
        self.silences = 0
        self.history.append({"role": "user", "content": text})
        if OPT_OUT.search(text):
            return self._finish("opted_out")
        if self.turns > MAX_TURNS:
            return self._finish("handoff")

        started = time.perf_counter()
        try:
            turn = self._ask_model()
        except Exception:  # forget this turn so the caller can say it again
            self.history.pop()
            self.turns -= 1
            raise
        self.latencies.append(time.perf_counter() - started)
        return self._apply(turn)

    def _ask_model(self) -> Turn:
        messages = [{"role": "system", "content": self._system()}, *self.history]
        for attempt in range(2):
            try:
                return Turn.model_validate(providers.chat_json(messages, SCHEMA))
            except ValueError:  # bad JSON or a value outside the schema
                if attempt:
                    raise
                self.guards.append("invalid_json")

    def _apply(self, turn: Turn) -> str:
        said = self._caller_text()
        for s in turn.slots:
            quote = _words(s.quote)
            if quote and s.value.strip() and f" {quote} " in f" {said} ":
                self.slots[s.name] = s.value.strip()
            else:
                self.guards.append(f"unsupported_slot:{s.name}:{s.quote}")

        if turn.intent == "opt_out":
            return self._finish("opted_out")
        if turn.action == "end_wrong_number":
            return self._finish("wrong_number")
        if turn.action == "handoff":
            return self._finish("handoff")

        reply, self.asking = turn.reply.strip(), turn.asking
        if not _numbers(reply) <= _numbers(" ".join([FACTS, said, *self.slots.values()])):
            self.guards.append("invented_number")
            reply = self._in_callers_language(CONFIRM_LATER)
            if self.missing():
                reply += " " + self._ask_missing()
        if turn.action == "end_not_interested":
            return self._finish("not_interested", reply)
        if turn.action == "book":
            if not self.missing():
                if not self.fee_said() and "24000" not in reply.replace(",", ""):
                    self.guards.append("fee_added")
                    reply += " " + self._in_callers_language(FEE_NOTE)
                return self._finish("booked", reply)
            self.guards.append("early_booking")
            reply = self._ask_missing()
        self.history.append({"role": "assistant", "content": reply})
        return reply
