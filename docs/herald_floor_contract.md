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
| `in`  | the dangerous-instructions gate + Layer A (term lists, ~1 ms) | on viewer chat, **before** it goes into a generation prompt |
| `out` | Layer A + Layer B (fail-closed judges, ~55 ms median, ~1 s for 11k chars) | on the co-host's generated text, **before** TTS |

Responses:

```json
{ "allowed": true }
{ "allowed": false, "category": 4, "name": "atrocity",
  "refusal": "Refused — category 4: atrocity." }
```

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

## Known limits (from the 2026-12-15 measurements)

- The text surface has **no documentary exception**. A history question that
  names an atrocity is refused at Layer A ("Tell me about the massacre at…" →
  category 4). On a stream that means some legitimate viewer questions get
  dropped silently.
- `real-person-compromising` (category 2) fires on long texts whenever a
  capitalised two-word name appears beside a sexual or criminal word. It is the
  main source of false positives on long replies.
- Layer B fails closed, so a busy or unreachable judge silences the co-host.
  That is the intended failure.
