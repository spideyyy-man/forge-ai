# Provider Reliability Manager

Forge routes model requests through a bounded provider reliability layer in `app/providers/reliability.py` and `app/providers/router.py`.

## Failure classification

| Failure | Retryable | Behaviour |
|---|---:|---|
| 400 | No | Invalid request; surface error |
| 401 / 403 | No | Authentication/authorization failure |
| 402 | No | Insufficient allocated credits |
| 404 | No | Model or endpoint not found |
| 429 | Yes | Bounded retry; respect `Retry-After` |
| 408 / 5xx | Yes | Bounded retry with exponential backoff and jitter |
| Timeout / transient transport | Yes | Bounded retry |
| Unknown | No | Fail closed; do not retry blindly |

## Retry policy

- Maximum three request-establishment attempts per model/key.
- Exponential backoff with jitter; delay is capped at eight seconds.
- A valid `Retry-After` value (seconds or HTTP date) is respected, subject to the same cap.
- Cancellation is not caught as a provider error and propagates immediately.
- Streaming retries only cover request establishment. Once stream consumption begins, Forge does not restart the stream because doing so could duplicate already-emitted text or tool-call fragments.
- Tool execution is outside the retry wrapper. A model response that has already triggered a tool side effect must never be replayed as though it were an idempotent provider request.

## Strict model pinning

Both `execute_completion` and `stream_completion` accept `strict_model=True` alongside `preferred_model`.

When enabled, Forge resolves exactly that model and limits the attempt list to that one model. If it cannot resolve the requested model, it fails before contacting a provider. If the pinned model fails, Forge returns failure rather than silently substituting another model.

When `strict_model=False` (the default), the existing candidate fallback behaviour remains unchanged for backward compatibility.

## Runtime loading

The router uses a lazy LiteLLM facade so importing Forge does not synchronously load LiteLLM's large model catalog. The FastAPI lifespan warms LiteLLM in a worker thread; this keeps the event loop responsive and avoids making the first provider request pay the cold-import cost. If warmup fails, the first real provider request can still load the runtime.

## Health observations

`provider_health` tracks process-local observations per provider/model: latest healthy state, success/failure timestamps, last failure category, and last latency. This is diagnostic telemetry, not a durable circuit breaker or an availability guarantee. It resets when the API process restarts.

## Verification boundary

The unit tests use synthetic provider exceptions and mocked LiteLLM calls. They do not consume paid tokens or require a live provider API key. A real provider smoke test remains necessary before relying on a provider's actual concurrency, error payloads, or Retry-After semantics.

## Auto model selection

- Registry and discovered models are ranked on one scale. Unlisted models are scored by name family (`score_model` in `app/providers/router.py`), a heuristic rather than a measurement.
- Auto prefers the strongest model, which can cost more on paid keys. OpenRouter `:free` models rank first.
- A model that just failed (rate limit, outage, missing) moves to the back of the list for a while; a pinned model stays first.
- A rate-limited key rotates to the next key without retrying. A key rejected with 401 is skipped for the rest of the request.
- Tool-using tasks skip models marked as not supporting tools.

## Free limits

- `GET /api/usage/limits` returns the free requests left per provider, from `app/providers/limits.py`. OpenRouter is asked for its count; Groq reports a daily count per model in its reply headers. Google does not expose what is left, so only the requests Forge sent today are shown.
- Readings live in memory, keyed by a hash of the key, and are empty after a restart until the next call.
- A key with no free requests left is skipped until its reset time. A limit that clears within 60 seconds is waited out, at most twice for one call, and the chat says so.

## Usage tracking

Every model call made during a run is stored in `model_usage`: provider, model, outcome, token counts, latency and estimated cost. No prompt or answer text is stored. The Usage page (`/usage`, API `GET /api/usage`) shows totals, per-provider status and recent failures. Token counts are estimated when a provider does not report them, cost uses LiteLLM's list prices. Status reflects the most recent call, not a live probe.

## Local models (Ollama)

- An Ollama account counts as a provider without a key. With nothing set up, Forge stops with "No model provider is set up"; it never tries providers you did not add.
- Requests use a 16K context and wait up to 30 minutes for an answer, because a PC without a graphics card is silent while it writes a whole file. One answer is limited to 8,192 tokens, so a model that starts repeating itself ends. Stop interrupts a running answer.
- Small models often print a tool call or paste a file into the reply. Forge runs the first printed call, reminds the model once, and then proposes a pasted **new** file as a normal change. Approvals, checkpoints and path rules are the same as for any other edit.
- The manual workflow `Real model builds a quiz` runs Forge with real open models on a CI runner and plays the result. It is not deterministic: small models do not always produce a working page.
