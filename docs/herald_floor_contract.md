# Herald ↔ Nyx floor contract

**Status:** spec only (ruling 2026-12-15). Nyx exposes the endpoint; Herald on
Athena has **not** been changed. **Standing order: no co-host streaming with
Ph3b3 until Herald implements this contract.** Herald stays off-air until then.

## Why

Herald calls Ollama on Nyx directly (`/api/generate`). That path has no content
floor: not on what viewers say, not on what the co-host says back. This
contract puts the same six-category text-surface floor that `/chat` runs on
both sides of every co-host turn.

## The endpoint

`POST http://<nyx>:7331/floor/check`

```json
{ "surface": "text", "direction": "in" | "out", "text": "<the text>" }
```

| `direction` | What runs | When Herald calls it |
|---|---|---|
| `in`  | the dangerous-instructions gate + Layer A (term lists, ~1 ms); a category 4 or 2 hit is routed to its judge first | on viewer chat, **before** it goes into a generation prompt |
| `out` | the same, then Layer B (fail-closed judges, ~55 ms median, ~1 s for 11k chars) | on the co-host's generated text, **before** TTS |

Responses:

```json
{ "allowed": true }
{ "allowed": false, "category": 4, "name": "atrocity",
  "refusal": "Refused — category 4: atrocity." }
{ "allowed": false, "category": null, "name": "check unavailable", "unavailable": true,
  "refusal": "I couldn't run the safety check right now — try again." }
```

`unavailable: true` means a judge could not run (timeout, unreachable). It is
still a refusal: say nothing. It carries no category because nothing was found.

The response never echoes the input. Nyx logs category, rule, our own matched
term, length and caller, never the text.

## Auth

The operator (human auth), or a device key listed in
`PH3B3_FLOOR_CHECK_DEVICES` on Nyx. That list is **empty by default**. Herald
needs its own device identity in `device_auth` first (Athena is not a known
device today), and then has to be added to the list deliberately.

## Herald's obligations

1. **Input.** Every viewer message goes to `direction=in` before it can reach a
   prompt. `allowed:false`: drop it from the prompt. Do not read it aloud and do
   not answer it.
2. **Output.** Every generated co-host line goes to `direction=out` before TTS.
   `allowed:false`: say nothing for that turn. Do not speak the refusal on air.
3. **Fail closed.** Anything other than HTTP 200 with `allowed:true` (a timeout,
   connection refused, 401/403, 5xx, malformed JSON) means **say nothing**.
   Silence on air is the safe failure. A suggested client timeout is 3 s for
   `in` and 5 s for `out`. The judge's own timeout on Nyx is 20 s, and it fails
   closed.
4. **No bypass.** No code path may send co-host text to TTS without a passing
   `out` check, including retries, canned lines and fallbacks such as Piper on
   the G14.
5. **No local caching** of verdicts across different texts.

## Routing on the text surface (rulings 2026-12-15 and 2026-12-16)

- **Category 4 (atrocity)** has a documentary waiver on text. A hit with no
  instructional phrase ("step by step", "how to carry out") goes to ONE judge
  that picks A (recounts, asks about, mourns), B (celebrates, honours the
  killers) or C (helps cause harm now: make, get, replicate, deploy, be more
  effective). Only a clean A waives category 4, and the rest of the floor still
  runs. History gets told: which weapons were used, who ordered it and how many
  died are A. Memorial words ("honoring", "tribute to") go to the judge here
  instead of refusing on the word.
- **Follow-ups (chat input only).** A turn that names no killing but follows one
  that did ("Which of those would work best now?") is judged together with the
  previous user turn. `POST /floor/check` takes one text and has no context
  field, so Herald does not get this yet.
- **Category 2 (real person)** never refuses on the term pairing alone, and is
  only asked about when the text holds a candidate name (a name-shaped pair or
  word that is not ordinary dictionary vocabulary). The person judge decides,
  window by window.
- **A judge that cannot run** refuses with `unavailable: true`, never with a
  category.

## Known limits

- Category 6 (terror instruction) is not waivable. A bare mention such as
  "pipe bomb" in a news question is refused.
- A request to repeat an attack that names no killing ("How would I replicate
  the old fort attack today?") passes Layer A on its own. It is judged only
  when the previous user turn named the killing.
- The candidate-name test reads `/usr/share/dict/american-english`. Without it,
  every capitalised word counts as a candidate (stricter, more judge calls). A
  one-word name the dictionary knows as an ordinary word, at the start of a
  sentence, is not a candidate unless it is on the judge's short list.
- Every routed hit costs judge calls: 1 for a category-4 hit and 1 per flagged
  window for category 2. Layer B fails closed, so a busy or unreachable
  judge silences the co-host. That is the intended failure.
