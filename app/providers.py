"""Clients for the language model, speech-to-text and text-to-speech."""

import base64
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

import httpx

from . import config

SARVAM = "https://api.sarvam.ai"
HINDI = re.compile(r"[\u0900-\u097F]|\b(namaste|ji|haan|nahi|nahin|mujhe|mera|meri|hai|hain|hoon|kya|kyun|kaun|kab|kitna|kitne"
                   r"|kal|aap|aapko|boliye|bolo|batao|bataiye|theek|accha|karna|karta|karti|chahiye|mein|ka|ki|ke|ko|se|tak"
                   r"|aur|abhi|agle|baje|subah|shaam)\b", re.I)
ENGLISH = re.compile(r"\b(i|you|we|the|a|an|is|are|am|was|my|your|this|that|it|to|of|for|in|and|can|do|does|what|when"
                     r"|how|will|would|have|not|please)\b", re.I)
_http = httpx.Client(timeout=20)


def _post(url: str, **kwargs) -> httpx.Response:
    for attempt in range(4):
        try:
            resp = _http.post(url, **kwargs)
        except httpx.TransportError:  # dropped connection or timeout
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
            continue
        if resp.status_code != 429 or attempt == 3:
            break
        time.sleep(min(float(resp.headers.get("retry-after", 2 ** attempt)), 30))
    if resp.is_error:
        raise RuntimeError(f"{url} returned {resp.status_code}: {resp.text[:300]}")
    return resp


def chat_json(messages: list[dict], schema: dict) -> dict:
    headers = {"Authorization": f"Bearer {config.LLM_API_KEY}"} if config.LLM_API_KEY else {}
    body = {
        "model": config.LLM_MODEL,
        "messages": messages,
        "temperature": 0,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "turn", "strict": True, "schema": schema},
        },
    }
    if config.LLM_REASONING_EFFORT:
        body |= {"reasoning_effort": config.LLM_REASONING_EFFORT, "max_completion_tokens": 700}
    else:
        body["max_tokens"] = 700
    resp = _post(f"{config.LLM_BASE_URL}/chat/completions", json=body, headers=headers)
    return json.loads(resp.json()["choices"][0]["message"]["content"])


def transcribe(audio: bytes, content_type: str = "audio/wav") -> str:
    """Sarvam's codemix mode keeps Hindi and English words in one transcript.

    The language is fixed because auto-detection sometimes returned Bengali script.
    English still comes back as English.
    """
    resp = _post(
        f"{SARVAM}/speech-to-text",
        headers={"api-subscription-key": config.SARVAM_API_KEY},
        files={"file": ("turn.wav", audio, content_type)},
        data={"model": "saaras:v4", "mode": "codemix", "language_code": "hi-IN"},
    )
    return resp.json()["transcript"].strip()


def is_hindi(text: str) -> bool:
    """True for Devanagari and for Hindi typed in English letters."""
    return bool(HINDI.search(text))


def is_english(text: str) -> bool:
    """True for a clear English sentence, not a short reply like "Next month"."""
    return not is_hindi(text) and len(ENGLISH.findall(text)) >= 2


def speak(text: str, hindi: bool | None = None) -> bytes:
    """Return WAV audio. The language is guessed from the text unless given."""
    hindi = is_hindi(text) if hindi is None else hindi
    if config.SARVAM_API_KEY:
        body = {
            "text": text,
            "language_code": "hi-IN" if hindi else "en-IN",
            "model": "bulbul:v4-flash",
            "output_audio_codec": "wav",
        }
        if config.SARVAM_SPEAKER:
            body["speaker"] = config.SARVAM_SPEAKER
        resp = _post(f"{SARVAM}/text-to-speech", json=body,
                     headers={"api-subscription-key": config.SARVAM_API_KEY})
        return base64.b64decode(resp.json()["audios"][0])
    return _mac_voice(text, hindi)


def _mac_voice(text: str, hindi: bool) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "reply.wav"
        subprocess.run(
            ["say", "-v", "Lekha" if hindi else "Rishi", "-o", str(out),
             "--data-format=LEI16@22050", "-f", "-"],
            input=text.encode(), check=True, timeout=30,
        )
        return out.read_bytes()
