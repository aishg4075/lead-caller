# Lead Caller

A voice agent that qualifies leads for a course in Hindi, English or a mix, and books a counsellor callback. It runs in a browser. Saral Skills, the course and all scripted callers are made up.

| Prompt | Task success | Clean calls |
|---|---|---|
| v1 | 100% | 66.7% |
| v2 | 100% | 84.6% |
| v3 | 100% | 94.9% |

These are 26 scripted calls run three times each. On 14 held-out calls run once with synthetic speech, v3 completed all 14 cleanly, with a median reply time of 2.35 s. It has not been tested with real callers. The reasons for each prompt change are in [prompts/CHANGELOG.md](prompts/CHANGELOG.md).

**Flow:** microphone → Sarvam speech-to-text → language model → checks in code → Sarvam text-to-speech → speaker

The model proposes each turn as JSON. Code in `app/agent.py` then:

- keeps a detail only if the model can quote the caller saying it
- blocks a booking until all five details are known
- replaces a reply that states a fee or other number (3+ digits) that is not in the fact sheet
- ends the call straight away when someone asks not to be called

## Set up

Needs Python 3.11 or newer.

```bash
pip install -r requirements.txt
```

```bash
cp .env.example .env
```

Paste two keys into `.env`: `LLM_API_KEY` (OpenAI) and `SARVAM_API_KEY`. Git ignores this file. Then check them:

```bash
python3 -m app.check
```

Without a Sarvam key you type the caller's lines and a macOS voice replies. `.env.example` also shows how to use a free local model, but the 3B model only checks that the setup works. In testing it invented details the caller never gave and could not finish a booking.

Then start it and open http://localhost:8000:

```bash
python3 -m uvicorn app.server:app --port 8000
```

Each call is saved in `calls/`, which Git ignores because it can hold personal details.

## Test a prompt

```bash
python3 -m eval.run_eval --prompt v1
```

This runs 26 scripted development calls and saves every transcript in `eval/results/`. A call passes only if it ends the right way and every expected detail is right. A call is *clean* only if it also sounds right: no reply over 30 words, no question asked twice, no fee repeated without reason, no switch to English for a Hindi caller, and no male verb forms for Asha.

1. Run v1 and read the failed transcripts.
2. Copy `prompts/v1.md` to `v2.md`, change one thing, and note the reason in `prompts/CHANGELOG.md`.
3. Run it again. Repeat for v3.
4. When the prompt is final, run the 14 held-out calls once with `--split test` and report that score as it is.

Compare prompts only on the same model, and use `--repeat 3 --workers 8`: replies vary between runs of the same prompt, so one run is not enough to compare two versions.

Add `--voice` to include speech recognition. Each scripted line is spoken by a synthetic voice and transcribed before the agent sees it:

```bash
python3 -m eval.run_eval --prompt v1 --voice
```

## Limits

- `--voice` uses clean synthetic speech, so real callers with noise and accents will score lower. Never describe it as testing with people.
- The scripted caller trusts the model's `asking` field, so check in transcripts that it matches the reply.
- Active calls are kept in memory and end if the server restarts. There is no login, so keep it on localhost.
- It does not dial phone numbers. Real sales calls in India need consent and must follow TRAI rules.
- Get consent before recording or saving a test caller's words.
