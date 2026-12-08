# Collector fixtures

Recorded responses so collector contract tests run with no network and no API
key. Content is synthetic; the *shape* mirrors the real responses.
`serp_monid_response.json` is the exception: a real Baidu response recorded on
2026-12-03, with the price, billing and hint fields removed.

| Fixture | Replayed by |
|---|---|
| `serp_brave_response.json` | `python collectors/serp.py --fixture collectors/fixtures/serp_brave_response.json` |
| `serp_serpbase_response.json` | `python collectors/serp.py --engine serpbase --fixture collectors/fixtures/serp_serpbase_response.json` |
| `serp_serply_response.json` | `python collectors/serp.py --engine serply --fixture collectors/fixtures/serp_serply_response.json` |
| `serp_goanyapi_response.json` | `python collectors/serp.py --engine goanyapi --fixture collectors/fixtures/serp_goanyapi_response.json` |
| `serp_monid_response.json` | `python collectors/serp.py --engine monid --fixture collectors/fixtures/serp_monid_response.json` |
| `pages/<page-slug>.html` | `python collectors/page.py --fixture collectors/fixtures/pages/` |

Page fixtures are matched by slug: `https://example.com/pricing` resolves to
`pages/example-com-pricing.html` (see `_common.slugify`). To record a new one,
save the real response body under the slug name and never commit private data.
