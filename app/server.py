"""Web page and API for talking to the agent in a browser."""

import base64
import json
import time
import uuid
from datetime import datetime

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from . import config, providers
from .agent import OPENING, Call

app = FastAPI(title="Lead Caller")
calls: dict[str, Call] = {}


def _audio(text: str) -> str | None:
    try:
        return base64.b64encode(providers.speak(text)).decode()
    except Exception as e:  # the call can go on in text if speech fails
        print(f"text-to-speech failed: {e}")
        return None


def _save(call_id: str, call: Call, timings: list[dict]) -> None:
    folder = config.ROOT / "calls"
    folder.mkdir(exist_ok=True)
    (folder / f"{call_id}.json").write_text(json.dumps({
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "prompt": call.prompt_version, "model": config.LLM_MODEL, "outcome": call.outcome,
        "slots": call.slots, "guards": call.guards, "timings": timings, "transcript": call.history,
    }, indent=1, ensure_ascii=False))


timings: dict[str, list[dict]] = {}


@app.get("/")
def page() -> FileResponse:
    return FileResponse(config.ROOT / "app" / "static" / "index.html")


@app.post("/api/start")
def start() -> dict:
    call_id = uuid.uuid4().hex[:12]
    calls[call_id], timings[call_id] = Call(), []
    return {"call_id": call_id, "reply": OPENING, "audio": _audio(OPENING),
            "can_listen": bool(config.SARVAM_API_KEY)}


@app.post("/api/turn")
def turn(call_id: str = Form(), text: str = Form(""), audio: UploadFile | None = File(None)) -> dict:
    call = calls.get(call_id)
    if call is None or call.outcome:
        raise HTTPException(404, "This call has ended. Start a new one.")
    t0 = time.perf_counter()
    try:
        if audio is not None:
            if not config.SARVAM_API_KEY:
                raise HTTPException(400, "Add SARVAM_API_KEY to .env to use the microphone.")
            text = providers.transcribe(audio.file.read(), audio.content_type or "audio/wav")
        t1 = time.perf_counter()
        reply = call.respond(text)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"The agent could not answer: {e}") from e
    t2 = time.perf_counter()
    spoken = _audio(reply)
    t3 = time.perf_counter()
    timings[call_id].append({"listen": round(t1 - t0, 2), "think": round(t2 - t1, 2),
                             "speak": round(t3 - t2, 2), "total": round(t3 - t0, 2)})
    _save(call_id, call, timings[call_id])
    return {"heard": text, "reply": reply, "audio": spoken, "slots": call.slots,
            "missing": call.missing(), "outcome": call.outcome, "timing": timings[call_id][-1]}
