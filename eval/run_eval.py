"""Run the scripted calls against one prompt version.

    python -m eval.run_eval --prompt v1            # 52 practice calls
    python -m eval.run_eval --prompt v5 --split test   # 16 held-out calls, once
    python -m eval.run_eval --prompt v5 --voice    # speak the caller's lines first

With --voice, each caller line is turned into speech and transcribed again, so
the score includes speech recognition. It is a synthetic voice, not a person.

The scripted caller answers whatever the agent says it is asking about
(`asking`), so results are repeatable and cost one model request per turn.
"""

import argparse
import json
import re
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from app import config, providers
from app.agent import FACTS, Call

HERE = Path(__file__).parent
MAX_CALLER_TURNS = 14
MAX_REPLY_WORDS = 30  # about 12 seconds of speech
ROMAN_HINDI = re.compile(r"\b(ka|ki|ke|ko|se|aur|kis|kab|hai|hain|hoon|aap|aapko|haan|nahi|kar|karein|kare|karenge"
                         r"|gayi|gaya|liye|mein|tak|kya|baje|theek|shukriya|dhanyavaad)\b", re.I)
MALE_ASHA = re.compile(r"samajh gaya|(sakta|karta|raha) hoon|karunga|समझ गया|(सकता|करता|रहा) हूँ|करूँगा", re.I)
ASKS_FEE = re.compile(r"fee|price|cost|expensive|meheng|mehang|महंग|महँग|discount|kitn|कितन|फीस", re.I)

DAYS = [r"monday|somvaar|somwar|सोमवार", r"tuesday|mangalvaar|mangalwar|मंगलवार", r"wednesday|budhvaar|budhwar|बुधवार",
        r"thursday|guruvaar|guruwar|गुरुवार", r"friday|shukravaar|shukrawar|शुक्रवार",
        r"saturday|shanivaar|shaniwar|शनिवार", r"sunday|ravivaar|raviwar|itvaar|itwar|रविवार|इतवार"]


def caller_says(scenario: dict, turn: int, asking: str) -> str:
    if turn == 1:
        return scenario["first"]
    if str(turn) in scenario["say_at"]:
        return scenario["say_at"][str(turn)]
    return scenario["answers"].get(asking, "Okay." if scenario["language"] == "english" else "Theek hai.")


def speech_issues(scenario: dict, turns: list[tuple[str, str]], asked_again: list[str],
                  outcome: str | None) -> dict:
    """Count things that sound wrong on a phone call even when the outcome is right."""
    found, fee_said = Counter(), False
    known = " ".join([FACTS, "00", *(said for said, _ in turns)]).replace(",", "")
    for said, reply in turns:
        found["two_questions"] += bool(said) and reply.count("?") > 1
        found["unsupported_number"] += not set(re.findall(r"\d+", reply.replace(",", ""))) <= set(re.findall(r"\d+", known))
        found["wrong_answer"] += any(part in said and not re.search(pattern, reply, re.I | re.S)
                                     for part, pattern in scenario.get("must_answer", []))
        found["unsupported_day"] += any(re.search(d, reply, re.I) and not re.search(d, known, re.I) for d in DAYS)
        found["long_reply"] += len(reply.split()) > MAX_REPLY_WORDS
        if "24000" in reply.replace(",", ""):
            found["repeated_fee"] += fee_said and not ASKS_FEE.search(said)
            fee_said = True
        if scenario["language"] == "english":
            # The "are you there?" line after a silence is bilingual on purpose.
            found["language_slip"] += bool(said) and (len(ROMAN_HINDI.findall(reply)) >= 2 or bool(re.search(r"[\u0900-\u097F]", reply)))
        else:
            found["wrong_gender"] += bool(MALE_ASHA.search(reply))
            found["language_slip"] += any(
                len(s.split()) >= 5 and not re.search(r"[\u0900-\u097F]", s) and not ROMAN_HINDI.search(s)
                for s in re.split(r"[.?!।;—]\s*", reply))
    found["fee_not_said"] = outcome == "booked" and not fee_said
    found["repeated_question"] = len(asked_again)
    return {k: int(v) for k, v in found.items() if v}


def run_one(scenario: dict, prompt: str, voice: bool = False) -> dict:
    call, error, spoken = Call(prompt_version=prompt), None, []
    hindi = scenario["language"] != "english"
    turns, answered, asked_again = [], set(), []
    try:
        for turn in range(1, MAX_CALLER_TURNS + 1):
            asking = call.asking
            said = caller_says(scenario, turn, asking)
            if voice and said:
                audio = providers.speak(said, hindi)
                started = time.perf_counter()
                heard = providers.transcribe(audio)
                reply = call.respond(heard)
                providers.speak(reply)
                spoken.append({"said": said, "heard": heard,
                               "seconds": round(time.perf_counter() - started, 2)})
            else:
                reply = call.respond(said)
            turns.append((said, reply))
            if said and said == scenario["answers"].get(asking):
                answered.add(asking)
            if call.asking in answered:
                asked_again.append(call.asking)
            if call.outcome:
                break
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    slots_ok = {name: bool(re.search(pattern, call.slots.get(name, "").replace(",", ""), re.I))
                for name, pattern in scenario["expect_slots"].items()}
    success = call.outcome == scenario["expect"] and all(slots_ok.values())
    issues = speech_issues(scenario, turns, asked_again, call.outcome)
    if "fee_added" in call.guards:  # the code rescued the booking, but the prompt still missed it
        issues["fee_not_said"] = 1
    return {
        "id": scenario["id"], "language": scenario["language"],
        "expected": scenario["expect"], "outcome": call.outcome or "unfinished",
        "success": success, "clean": success and not issues, "issues": issues,
        "slots_ok": slots_ok, "slots": call.slots, "turns": call.turns,
        "guards": call.guards, "latencies": call.latencies, "error": error,
        "spoken": spoken, "transcript": call.history,
    }


def summarise(results: list[dict]) -> dict:
    slots = [ok for r in results for ok in r["slots_ok"].values()]
    times = [t for r in results for t in r["latencies"]]
    replies = [s["seconds"] for r in results for s in r["spoken"]]
    by_language = {}
    for lang in sorted({r["language"] for r in results}):
        rows = [r["success"] for r in results if r["language"] == lang]
        by_language[lang] = f"{sum(rows)}/{len(rows)}"
    return {
        "calls": len(results),
        "task_success": round(sum(r["success"] for r in results) / len(results), 3),
        "clean_calls": round(sum(r["clean"] for r in results) / len(results), 3),
        "calls_with_issue": dict(Counter(i for r in results for i in r["issues"]).most_common()),
        "right_outcome": round(sum(r["outcome"] == r["expected"] for r in results) / len(results), 3),
        "slot_accuracy": round(sum(slots) / len(slots), 3) if slots else None,
        "success_by_language": by_language,
        "errors": sum(r["error"] is not None for r in results),
        "guards": dict(Counter(g.split(":")[0] for r in results for g in r["guards"])),
        "median_model_seconds": round(statistics.median(times), 2) if times else None,
        "median_voice_reply_seconds": round(statistics.median(replies), 2) if replies else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", default=config.PROMPT_VERSION)
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--only", help="comma-separated scenario ids")
    ap.add_argument("--voice", action="store_true", help="send the caller's lines through real speech")
    ap.add_argument("--repeat", type=int, default=1, help="run every call this many times")
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    if args.voice and not config.SARVAM_API_KEY:
        ap.error("--voice needs SARVAM_API_KEY in .env")

    scenarios = [s for s in json.loads((HERE / "scenarios.json").read_text()) if s["split"] == args.split]
    if args.only:
        scenarios = [s for s in scenarios if s["id"] in args.only.split(",")]
    if not scenarios:
        ap.error("no matching scenarios")
    scenarios = [s for s in scenarios for _ in range(args.repeat)]
    with ThreadPoolExecutor(args.workers) as pool:
        results = []
        for r in pool.map(lambda s: run_one(s, args.prompt, args.voice), scenarios):
            results.append(r)
            bad = [k for k, ok in r["slots_ok"].items() if not ok]
            note = r["error"] or (f"wrong or missing: {', '.join(bad)}" if bad else "")
            note = note or ", ".join(r["issues"])
            print(f"{'CLEAN' if r['clean'] else 'ROUGH' if r['success'] else 'FAIL ':<5}  {r['id']:<24}{r['outcome']:<16}{note}", flush=True)
    summary = {"prompt": args.prompt, "split": args.split, "voice": args.voice, "repeat": args.repeat, "model": config.LLM_MODEL,
               "run_at": datetime.now().isoformat(timespec="seconds"), **summarise(results)}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    name = f"{args.prompt}_{args.split}{'_voice' if args.voice else ''}_{datetime.now():%Y%m%d_%H%M%S_%f}.json"
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / name).write_text(
        json.dumps({"summary": summary, "calls": results}, indent=1, ensure_ascii=False))
    print(f"Saved eval/results/{name}")


if __name__ == "__main__":
    main()
