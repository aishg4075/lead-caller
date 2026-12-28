# Prompt log

Change one group of related things at a time, and write down why before running the evaluation.
Model: gpt-6-luna. Every prompt was run on the same 52 practice calls, three times each (156 calls), with the same code and the same scoring.

| Version | What changed | Failure that led to it | Task success | Clean calls |
|---|---|---|---|---|
| v1 | Baseline | none | 97.4% (152/156) | 57.7% (90/156) |
| v2 | 25-word limit, no unasked course details, fee said once, short booking confirmation | Replies of up to 75 words after booking, fee repeated | 95.5% (149/156) | 70.5% (110/156) |
| v3 | Reply fully in the caller's language, female Hindi forms, natural wording for the status question, firmer fee rule | Male verb forms, English in Hinglish calls, fee still repeated | 98.1% (153/156) | 75.6% (118/156) |
| v4 | English callers get only English, accept short answers, save corrections, check earlier replies before saying the fee | Hinglish replies to English callers, repeated questions, repeated fee | 100% (156/156) | 59.6% (93/156) |
| v5 | The prompt is told which language to speak and whether the fee was already said, answer worries before the next question, one question per reply, never pick a time for the caller | The v4 fee rule went too far: 60 of 156 calls were booked without the model saying the fee. "Weekend, after 10" was confirmed as Saturday at 10 | 100% (156/156) | 99.4% (155/156) |

v5 was improved on these practice calls, so its score here is not a forecast. The unseen calls below are the fairer number.

## Unseen calls

16 new calls were written before v5 was first run and used once, after v5 was final, with synthetic speech.

| Prompt | Task success | Clean calls | Median reply |
|---|---|---|---|
| v5 | 16/16 | 15/16 | 2.0 s |

The one call that was not clean: speech recognition heard "is hafte se" (from this week) as "is half tasy". The agent asked twice more, then booked correctly.

## Code changes made with v5

- The code decides whether the caller is speaking Hindi or English. When the prompt decided, it sometimes answered English callers in Hindi.
- The code tracks whether the fee has been said, and adds it to the booking if the model forgot. The score still counts that as a fault of the prompt.
- If a model request fails, the turn is forgotten so the caller can say it again.

## Scoring changes

Earlier scores in this log were too high, because the score missed some faults. It now also counts:

- Hinglish or Hindi replies to English callers
- bookings where the model never said the fee
- caller questions that were not answered
- two questions in one reply
- numbers or days that neither the caller nor the fact sheet mentioned

v4 was logged as 100% before the fee check existed. With it, v4 scores 59.6%. The 26 calls once held out for v3 and v4 are now practice calls, because their results had been read.
