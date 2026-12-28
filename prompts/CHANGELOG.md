# Prompt log

Change one group of related things at a time, and write down why before running the evaluation.
Model: gpt-6-luna. Development runs use 26 scripted calls, three times each (78 calls).

| Version | What changed | Failure that led to it | Task success | Clean calls |
|---|---|---|---|---|
| v1 | Baseline | none | 100% | 61.5% (48/78) |
| v2 | 25-word limit, no unasked course details, fee said once, short booking confirmation | Replies of up to 75 words after booking (16 calls), fee repeated (13 calls) | 100% | 76.9% (60/78) |
| v3 | Reply fully in the caller's language, female Hindi forms, natural wording for the status question, firmer fee rule | Male verb forms (5), English in Hinglish calls (3), fee still repeated (5) | 100% | 83.3% (65/78) |
| v4 | English callers get only English, accept short answers, save corrections, check earlier replies before saying the fee | Hinglish replies to English callers (10), repeated questions (2), repeated fee (2) | 100% | 100% (78/78) |

## Held-out calls, run once each with synthetic speech

| Prompt | Calls | Task success | Clean calls | Median reply |
|---|---|---|---|---|
| v3 | 14 (`--split test`) | 14/14 | 11/14 | 2.35 s |
| v4 | 12 new calls (`--split final`) | 12/12 | 12/12 | 2.06 s |

## Notes

- **Scoring change:** the first version of the clean-call score did not notice Hinglish replies to English callers. After adding that check, v1 to v3 were rescored from their saved transcripts. Their earlier scores were 66.7%, 84.6% and 94.9%.
- The v3 held-out results had been read before v4 was written, so v4 was tested on 12 new calls written before its first run.
- One v3 development run was thrown away because the internet connection dropped and 24 calls failed. The prompt was not changed before the rerun.
- **Next to improve:** v4 sometimes asks for a budget without ever saying the fee, so some callers would book without knowing the price.
