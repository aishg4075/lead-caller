"""Check both keys with one small request each: python -m app.check"""

import sys

from . import config, providers
from .agent import Call


def _try(name: str, step) -> bool:
    try:
        print(f"OK    {name}: {step()}")
        return True
    except Exception as e:
        print(f"FAIL  {name}: {e}")
        return False


def _model() -> str:
    call = Call()
    reply = call.respond("Haan boliye, main student hoon.")
    return f"{config.LLM_MODEL} replied in {call.latencies[0]:.1f} s: {reply}"


def _speech() -> str:
    said = "मुझे data analytics सीखना है।"
    return f"said {said!r}, heard {providers.transcribe(providers.speak(said))!r}"


def main() -> None:
    ok = True
    for name, key, step in (("Language model", config.LLM_API_KEY, _model),
                            ("Sarvam speech", config.SARVAM_API_KEY, _speech)):
        if key:
            ok &= _try(name, step)
        else:
            print(f"FAIL  {name}: no key in .env")
            ok = False
    sys.exit(not ok)


if __name__ == "__main__":
    main()
