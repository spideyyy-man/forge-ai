# Dahl provider integration

Forge registers Dahl as a first-class provider while reusing the existing OpenAI-compatible LiteLLM adapter. It does not introduce a Dahl-specific agent runtime.

## Configuration

- Provider type: `DAHL`
- Base URL: `https://inference.dahl.global/v1`
- Authentication: Bearer API key
- Model catalogue: `GET /v1/models` (live discovery)
- Chat completions: `POST /v1/chat/completions`
- Streaming: OpenAI-compatible server-sent events
- API keys entered in Forge are encrypted at rest and never returned by provider APIs.

Configure Dahl from **Models → Dahl Inference**. The provider base URL is preconfigured; paste the key allocated to your Dahl account. A positive token balance in the account pool is not sufficient unless tokens are allocated to that API key. For direct local API smoke tests, the key can be supplied through the `DAHL_API_KEY` environment variable; Forge's UI path stores each user's key encrypted in the provider account instead.

## Live model IDs

The live catalogue was checked on 2026-12-04. Forge discovers model IDs at runtime and does not treat this list as authoritative forever.

| Model ID | Context window | Tool calls | Vision |
|---|---:|---:|---:|
| `MiniMaxAI/MiniMax-M2.7` | 180,000 | Yes | No |
| `deepseek-ai/DeepSeek-V4-Flash-0731` | 400,000 | Yes | No |
| `zai-org/GLM-5.3-Flash` | 400,000 | Yes | No |

The model IDs are passed unchanged in the OpenAI-compatible request. Internally LiteLLM uses the `openai/` adapter prefix with Dahl's `api_base`.

## Documented provider responses

Dahl documents the following status meanings. The router currently preserves sanitized upstream errors; a dedicated typed error classifier and retry policy are a follow-up reliability milestone.

| HTTP status | Dahl meaning |
|---|---|
| 400 | Invalid request or unsupported feature |
| 401 | Missing or invalid API key |
| 402 | Insufficient tokens allocated to the key |
| 404 | Model is not currently offered, or endpoint path is wrong |
| 429 | Model concurrency/capacity or parallel request limit |
| 502 / 503 | Temporary upstream failure |
| Timeout | Provider did not respond within the request deadline |

Dahl's current models are text-only. Do not send image content. Tool calling is supported by the three live models above; Forge must still use the discovered capability metadata rather than assume all future Dahl models support tools.

## Operational boundaries

- Token balance is not a capacity guarantee.
- A 429 may mean model concurrency is full or the key/account has too many parallel requests.
- Model IDs can change; refresh discovery rather than relying on a stale static catalogue.
- Provider API keys must not be placed in source code, logs, frontend bundles, or committed environment files.
- Provider health, retry-after handling, user-configurable fallback chains, and strict no-silent-switch behavior remain a separate reliability milestone.
