# Prompt log

Change one group of related things at a time, and write down why before running the evaluation.
Model: gpt-6-luna. Development runs use 26 scripted calls, three times each (78 calls).

| Version | What changed | Failure that led to it | Task success | Clean calls |
|---|---|---|---|---|
| v1 | Baseline | none | 100% | 66.7% (52/78) |
| v2 | 25-word limit, no unasked course details, fee said once, short booking confirmation | Replies of up to 75 words after booking (16 calls), fee repeated (13 calls) | 100% | 84.6% (66/78) |
| v3 | Reply fully in the caller's language, female Hindi forms, natural wording for the status question, firmer fee rule | Male verb forms (5), English in Hinglish calls (3), fee still repeated (5) | 100% | 94.9% (74/78) |

**Held-out test, run once on v3 with synthetic speech:** 14 of 14 calls succeeded and were clean, with a median reply time of 2.35 s.

One v3 development run was thrown away because the internet connection dropped and 24 calls failed. The prompt was not changed before the rerun.

**Still open in v3:** the fee was repeated in 2 calls, and in 2 calls the agent asked again about something the caller had already answered, for example after "in instalments".
