import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_env()

LLM_BASE_URL = os.getenv("LLM_BASE_URL") or "http://localhost:11434/v1"
LLM_MODEL = os.getenv("LLM_MODEL") or "llama3.2:3b"
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "")  # OpenAI models only
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "")
SARVAM_SPEAKER = os.getenv("SARVAM_SPEAKER", "")
PROMPT_VERSION = os.getenv("PROMPT_VERSION") or "v4"
