# Lead Caller

A voice agent that qualifies leads for a course in Hindi, English or a mix, and books a counsellor callback. It runs in a browser. Saral Skills, the course and all scripted callers are made up.

| Prompt | Task success | Clean calls |
|---|---|---|
| v1 | 97.4% | 57.7% |
| v2 | 95.5% | 70.5% |
| v3 | 98.1% | 75.6% |
| v4 | 100% | 59.6% |
| v5 | 100% | 99.4% |

These are 52 scripted practice calls, run three times each. On 16 unseen calls run once with synthetic speech, v5 completed all 16, 15 of them cleanly, with a median reply time of 2.0 s. It has not been tested with real callers. The reasons for each prompt change, and for changes to the scoring, are in [prompts/CHANGELOG.md](prompts/CHANGELOG.md).

**Flow:** microphone → Sarvam speech-to-text → language model → checks in code → Sarvam text-to-speech → speaker

The model proposes each turn as JSON. Code in `app/agent.py` then:

- keeps a detail only if the model can quote the caller saying it
- blocks a booking until all five details are known
- replaces a reply that states a fee or other number (3+ digits) that is not in the fact sheet
- adds the fee to a booking if the caller has not heard it yet
- tells the model which language the caller is speaking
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
python3 -m eval.run_eval --prompt v5
```

This runs 52 scripted practice calls and saves every transcript in `eval/results/`. A call passes only if it ends the right way and every expected detail is right. A call is *clean* only if it also sounds right: the caller hears the fee, their questions are answered, no reply is over 30 words, no reply asks two questions, nothing is asked twice, the fee is not repeated without reason, no number or day is made up, the reply stays in the caller's language, and Asha uses female verb forms.

1. Run the current prompt and read the transcripts, including the ones that passed.
2. Copy the prompt to the next version, change one thing, and note the reason in `prompts/CHANGELOG.md`.
3. Run it again, and repeat until the faults are gone.
4. When the prompt is final, write new held-out calls, run them once and report that score as it is. The 16 `test` calls have already been used for v5.

Compare prompts only on the same model, and use `--repeat 3 --workers 8`: replies vary between runs of the same prompt, so one run is not enough to compare two versions.

Add `--voice` to include speech recognition. Each scripted line is spoken by a synthetic voice and transcribed before the agent sees it:

```bash
python3 -m eval.run_eval --prompt v5 --voice
```

## Limits

- `--voice` uses clean synthetic speech, so real callers with noise and accents will score lower. Never describe it as testing with people.
- Misheard words can be saved. In one check "agle mahine" (next month) was heard as "Eagle mahine" and saved as the start date, so the counsellor should confirm details.
- The scripted caller trusts the model's `asking` field, so check in transcripts that it matches the reply.
- Active calls are kept in memory and end if the server restarts. There is no login, so keep it on localhost.
- It does not dial phone numbers. Real sales calls in India need consent and must follow TRAI rules.
- Get consent before recording or saving a test caller's words.
