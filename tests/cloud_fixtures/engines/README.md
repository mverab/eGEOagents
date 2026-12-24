# Engine fixtures

Hand-written response bodies in the shape each provider returns, replayed by
`tests/test_cloud_engines.py` through a fake transport (no network, no keys).
Content is synthetic; domains are real so domain matching is exercised.

| Fixture | Provider response it stands for |
|---|---|
| `openai_ok.json` | Responses API + `web_search`: one search, five `url_citation` annotations (one repeated, all with `?utm_source=openai`) |
| `openai_no_citations.json` | Model answered without searching: no annotations |
| `openai_error_429.json` | HTTP 429 rate-limit error body |
| `perplexity_ok.json` | Sonar answer with `citations`, `search_results` (one extra source) and `usage.cost` |
| `perplexity_empty_citations.json` | Answer with empty `citations` and `search_results`, no `usage.cost` |
| `perplexity_error_401.json` | HTTP 401 invalid key |
| `gemini_ok.json` | `generateContent` + `google_search`: redirect `uri`s with domain titles, one page-title chunk, one direct URL, one repeated domain |
| `gemini_no_grounding.json` | Answer with no `groundingMetadata` |
| `gemini_error_503.json` | HTTP 503 overloaded |
| `gemini_blocked.json` | HTTP 200 with no candidates (`promptFeedback.blockReason`) |
| `ai_overview_ok.json` | GoAnyAPI `google-ai-overview` with an AI Overview (citations repeated across `results` and `serp_features`) |
| `ai_overview_no_overview.json` | GoAnyAPI: Google showed no AI Overview (`feature_available: false`) |
| `ai_overview_error_402.json` | HTTP 402 balance exhausted |
| `ai_overview_bad_code.json` | HTTP 200 with a `code` other than `"ok"` |
| `gateway_timeout_504.html` | Non-JSON 504 page from a proxy in front of any provider |

Timeouts and connection failures have no body: the tests raise them from the
fake transport.
