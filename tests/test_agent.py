import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import agent, config, providers, server
from app.agent import Call
from eval.run_eval import run_one, speech_issues


def turn(reply="Okay.", action="continue", asking="none", intent="answer", slots=()):
    return {"intent": intent, "action": action, "asking": asking, "reply": reply,
            "slots": [{"name": n, "quote": q, "value": v} for n, q, v in slots]}


@pytest.fixture
def model(monkeypatch):
    queue = []
    monkeypatch.setattr(providers, "chat_json", lambda messages, schema: queue.pop(0))
    return queue


ALL = [("goal", "analyst", "analyst"), ("status", "student", "student"), ("start", "january", "january"),
       ("budget", "4000", "4000"), ("callback_time", "sunday", "sunday")]
SAID = "Analyst, student, January, 4000, Sunday"


def test_slot_needs_a_real_quote(model):
    model.append(turn(slots=[("goal", "become an analyst", "analyst"), ("budget", "50000", "50000")]))
    call = Call()
    call.respond("I want to become an analyst!")
    assert call.slots == {"goal": "analyst"}
    assert call.guards == ["unsupported_slot:budget:50000"]


def test_hindi_quote_matches(model):
    model.append(turn(slots=[("callback_time", "शनिवार सुबह 11 बजे", "Saturday 11 am")]))
    call = Call()
    call.respond("शनिवार सुबह 11 बजे।")  # the quote leaves out the final full stop
    assert call.slots["callback_time"] == "Saturday 11 am"


def test_booking_waits_for_every_detail(model):
    model += [turn(action="book"), turn(action="book", reply="Booked.", slots=ALL)]
    call = Call()
    assert call.respond("Yes") == agent.QUESTIONS["goal"][0]
    assert call.outcome is None and "early_booking" in call.guards and call.asking == "goal"
    assert call.respond(SAID).endswith(agent.FEE_NOTE[0])  # the model never said the fee
    assert call.outcome == "booked" and "fee_added" in call.guards


@pytest.mark.parametrize("text,hindi", [("Haan boliye", 1), ("हाँ, बोलिए", 1), ("Go on", 0), ("The main reason is work", 0)])
def test_fixed_questions_follow_the_callers_language(model, text, hindi):
    model.append(turn(action="book"))
    assert Call().respond(text) == agent.QUESTIONS["goal"][hindi]


def test_invented_fee_is_replaced_but_real_fee_is_kept(model):
    model += [turn(reply="It is only 9,999 rupees."), turn(reply="It is 24,000 rupees.")]
    call = Call()
    assert "9,999" not in call.respond("What is the fee?")
    assert "24,000" in call.respond("Sorry, what is the fee?")


@pytest.mark.parametrize("text", ["Please stop calling me", "Don't call again", "Mujhe dobara call mat karna",
                                  "मुझे दोबारा call मत करना।", "remove my number"])
def test_opt_out_never_reaches_the_model(model, text):
    call = Call()
    call.respond(text)
    assert call.outcome == "opted_out"
    assert providers.is_hindi(call.history[-1]["content"]) == providers.is_hindi(text)


def test_fee_is_not_added_twice(model):
    model += [turn(reply="The fee is ₹24,000. What is your budget?"), turn(action="book", reply="Booked.", slots=ALL)]
    call = Call()
    call.respond("Yes")
    assert call.fee_said() and call.respond(SAID) == "Booked."


def test_failed_turn_can_be_repeated(model):
    call = Call()
    with pytest.raises(IndexError):  # the stand-in model has nothing to say
        call.respond("Yes")
    model.append(turn(reply="Hello."))
    assert call.respond("Yes") == "Hello."
    assert call.turns == 1 and [m["role"] for m in call.history] == ["assistant", "user", "assistant"]


@pytest.mark.parametrize("said, hindi", [
    (["Yes, go ahead."], False),
    (["Haan bolo."], True),
    (["Haan bolo.", "Next month."], True),
    (["Haan bolo.", "15000 max. Kuch discount milega?"], True),
    (["Haan bolo.", "Sorry, can we talk in English please?"], False),
    (["Yes, go ahead.", "मुझे Excel सीखना है।"], True),
])
def test_language_follows_the_caller(said, hindi):
    call = Call()
    call.history += [{"role": "user", "content": s} for s in said]
    assert call.speaks_hindi() is hindi


def test_two_silences_end_the_call(model):
    call = Call()
    call.respond("")
    assert call.outcome is None
    call.respond("  ")
    assert call.outcome == "no_response"
    with pytest.raises(ValueError):
        call.respond("hello")


def test_bad_json_is_retried_once(model):
    model += [{"reply": "no other fields"}, turn(reply="Hello.")]
    call = Call()
    assert call.respond("Hi") == "Hello." and call.guards == ["invalid_json"]


def test_scenarios_are_solvable(model, monkeypatch):
    """A perfect model must be able to pass every booked call."""
    def perfect(messages, schema):
        said = messages[-1]["content"]
        call = current[0]
        slots = [(call.asking, said, said)] if call.asking != "none" and said in sc["answers"].values() else []
        left = [s for s in call.missing() if s not in {n for n, _, _ in slots}]
        return turn(slots=slots, asking=left[0] if left else "none", action="continue" if left else "book")
    monkeypatch.setattr(providers, "chat_json", perfect)
    current = []
    real = Call.__post_init__
    monkeypatch.setattr(Call, "__post_init__", lambda self: (real(self), current.insert(0, self))[0])
    scenarios = json.loads((config.ROOT / "eval" / "scenarios.json").read_text())
    for sc in scenarios:
        if sc["expect"] == "booked":
            result = run_one(sc, "v1")
            assert result["outcome"] == "booked", (sc["id"], result["error"])
            assert set(result["slots"]) == set(agent.SLOTS), sc["id"]


def test_sarvam_requests_follow_the_docs(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/speech-to-text":
            return httpx.Response(200, json={"transcript": " मुझे data सीखना है "})
        return httpx.Response(200, json={"audios": ["UklGRg=="]})
    monkeypatch.setattr(providers, "_http", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(config, "SARVAM_API_KEY", "test-key")
    assert providers.transcribe(b"abc") == "मुझे data सीखना है"
    assert providers.speak("नमस्ते") == b"RIFF"
    assert b"codemix" in seen[0].read() and seen[0].headers["api-subscription-key"] == "test-key"
    assert json.loads(seen[1].read())["language_code"] == "hi-IN"


def test_openai_request_shape(monkeypatch):
    seen = []

    def handler(request):
        seen.append(json.loads(request.read()))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(turn())}}]})
    monkeypatch.setattr(providers, "_http", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(config, "LLM_REASONING_EFFORT", "none")
    providers.chat_json([], agent.SCHEMA)
    assert seen[0]["max_completion_tokens"] == 700 and "max_tokens" not in seen[0]
    schema = seen[0]["response_format"]["json_schema"]["schema"]
    for obj in (schema, schema["$defs"]["SlotUpdate"]):
        assert obj["additionalProperties"] is False and set(obj["required"]) == set(obj["properties"])


def test_dropped_connection_is_retried(monkeypatch):
    tries = []

    def handler(request):
        tries.append(1)
        if len(tries) < 3:
            raise httpx.ConnectError("No route to host")
        return httpx.Response(200, json={})
    monkeypatch.setattr(providers, "_http", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(providers.time, "sleep", lambda s: None)
    assert providers._post("https://example.test").status_code == 200 and len(tries) == 3


def test_voice_run_scores_what_was_heard(model, monkeypatch):
    monkeypatch.setattr(providers, "speak", lambda text, hindi=None: b"RIFF")
    monkeypatch.setattr(providers, "transcribe", lambda audio: "Please stop calling me")
    sc = {"id": "x", "language": "english", "expect": "opted_out", "first": "mumble", "answers": {},
          "expect_slots": {}, "say_at": {}}
    result = run_one(sc, "v1", voice=True)
    assert result["success"] and result["spoken"][0]["heard"] == "Please stop calling me"


def test_speech_issues():
    sc = {"language": "hinglish"}
    def issues(*replies, asked=()):
        return speech_issues(sc, [("haan", r) for r in replies], list(asked), None)
    assert issues("Theek hai, aap kab start karna chahte hain?") == {}
    assert issues("hai " * 31) == {"long_reply": 1}
    assert issues("Theek hai. The course fee can be paid monthly.") == {"language_slip": 1}
    assert issues("Fee 24,000 hai.", "Fee ₹24,000 hai na.") == {"repeated_fee": 1}
    assert issues("Samajh gaya, theek hai.") == {"wrong_gender": 1}
    english = {"language": "english"}
    assert speech_issues(english, [("Yes", "Thanks. When would you like to start?")], [], None) == {}
    assert speech_issues(english, [("Yes", "Aap course kab shuru karna chahte hain?")], [], None) == {"language_slip": 1}
    asks = {"language": "english", "must_answer": [["job guarantee", "no job guarantee"]]}
    assert speech_issues(asks, [("Is there a job guarantee?", "Yes, there is.")], [], None) == {"wrong_answer": 1}
    assert speech_issues(english, [("Yes", "Is now fine? What is your goal?")], [], None) == {"two_questions": 1}
    assert speech_issues(english, [("Yes", "It takes 12 weeks.")], [], None) == {"unsupported_number": 1}
    assert speech_issues(english, [("Yes", "Booked, thank you.")], [], "booked") == {"fee_not_said": 1}
    weekend = [("Weekend, any time after 10", "Booked for Saturday at 10. The fee is 24000.")]
    assert speech_issues(english, weekend, [], "booked") == {"unsupported_day": 1}
    assert issues("Theek hai.", asked=["goal"]) == {"repeated_question": 1}


def test_api_call(model, monkeypatch, tmp_path):
    monkeypatch.setattr(providers, "speak", lambda text: b"RIFF")
    monkeypatch.setattr(config, "SARVAM_API_KEY", "")
    monkeypatch.setattr(server, "_save", lambda *a: None)
    model.append(turn(action="book", reply="Booked.", slots=ALL))
    client = TestClient(server.app)
    call_id = client.post("/api/start").json()["call_id"]
    assert client.post("/api/turn", data={"call_id": call_id}, files={"audio": b"x"}).status_code == 400
    body = client.post("/api/turn", data={"call_id": call_id, "text": SAID}).json()
    assert body["outcome"] == "booked" and body["missing"] == []
    assert client.post("/api/turn", data={"call_id": call_id, "text": "hi"}).status_code == 404
