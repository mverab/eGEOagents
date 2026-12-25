#!/usr/bin/env bash
# Post-build verification for the E-GEO docs site.
# Usage: npm run build && ./verify.sh
set -u
cd "$(dirname "$0")"

DIST=dist
fail=0

check() {
  if [ -e "$1" ]; then
    echo "PASS  $2"
  else
    echo "FAIL  $2 (missing: $1)"
    fail=1
  fi
}

check "$DIST/index.html" "landing page built"
check "$DIST/docs/getting-started/index.html" "route /docs/getting-started/"
check "$DIST/docs/cli/index.html" "route /docs/cli/"
check "$DIST/docs/faq/index.html" "route /docs/faq/"
check "$DIST/concepts/what-is-geo/index.html" "route /concepts/what-is-geo/"
check "$DIST/compare/e-geo-vs-geo-optimizer-skill/index.html" "route /compare/e-geo-vs-geo-optimizer-skill/"
check "$DIST/guides/track-ai-citations/index.html" "route /guides/track-ai-citations/"
check "$DIST/llms.txt" "llms.txt present"
check "$DIST/llms-full.txt" "llms-full.txt present"
check "$DIST/robots.txt" "robots.txt present"
check "$DIST/sitemap-index.xml" "sitemap generated"

grep_check() {
  if grep -q "$1" "$2" 2>/dev/null; then
    echo "PASS  $3"
  else
    echo "FAIL  $3"
    fail=1
  fi
}

grep_check '"@type":"SoftwareApplication"' "$DIST/index.html" "SoftwareApplication JSON-LD in index.html"
grep_check '"@type":"Organization"' "$DIST/index.html" "Organization JSON-LD in index.html"
grep_check 'open-source Generative Engine Optimization (GEO) &amp; Answer Engine Optimization (AEO) toolkit (Python CLI + Claude Code skills), based on published GEO research (arXiv:2511.20867)' "$DIST/index.html" "canonical entity sentence visible on /"
grep_check 'id="answer-block"' "$DIST/index.html" "answer block present on /"
grep_check 'id="answer-card"' "$DIST/index.html" "hero answer-card element present on /"
grep_check '<loc>https://egeoagents.com/</loc>' "$DIST/sitemap-0.xml" "sitemap includes /"
# public URL audit form (openspec/changes/add-public-url-audit, landing-url-audit)
grep_check 'id="audit-form"' "$DIST/index.html" "audit form present on /"
grep_check 'name="url"' "$DIST/index.html" "audit form has a URL input"
grep_check 'name="query"' "$DIST/index.html" "audit form has an optional query input"
grep_check 'No account, no email' "$DIST/index.html" "audit form states no account or email is required"
grep_check 'id="audit-report"' "$DIST/index.html" "audit report container present on /"
# the form is visible only when built with PUBLIC_AUDIT_ENABLED=true (API live)
FORM_TAG="$(grep -o '<form[^>]*id="audit-form"[^>]*>' "$DIST/index.html" | head -1)"
if [ "${PUBLIC_AUDIT_ENABLED:-}" = "true" ]; then
  case "$FORM_TAG" in
    *' hidden'*) echo "FAIL  audit form hidden although PUBLIC_AUDIT_ENABLED=true"; fail=1 ;;
    *) echo "PASS  audit form visible (PUBLIC_AUDIT_ENABLED=true)" ;;
  esac
else
  case "$FORM_TAG" in
    *' hidden'*) echo "PASS  audit form hidden (PUBLIC_AUDIT_ENABLED not true)" ;;
    *) echo "FAIL  audit form visible although PUBLIC_AUDIT_ENABLED is not true"; fail=1 ;;
  esac
fi
# the audit docs page, its sidebar entry and its llms.txt line follow the same flag
if [ "${PUBLIC_AUDIT_ENABLED:-}" = "true" ]; then
  check "$DIST/docs/url-audit/index.html" "audit docs page built (PUBLIC_AUDIT_ENABLED=true)"
  grep_check '/docs/url-audit/' "$DIST/llms.txt" "llms.txt lists the audit docs page"
  grep_check 'href="/docs/url-audit/"' "$DIST/docs/getting-started/index.html" "sidebar links the audit docs page"
else
  # any built file: llms.txt, sitemap, sidebar, and pages that mention the audit (e.g. /pricing/)
  if [ -e "$DIST/docs/url-audit/index.html" ] || grep -rq '/docs/url-audit/' "$DIST"; then
    echo "FAIL  audit docs page, llms.txt line, sidebar entry or link built although PUBLIC_AUDIT_ENABLED is not true"
    fail=1
  else
    echo "PASS  audit docs page, llms.txt line and sidebar entry left out (PUBLIC_AUDIT_ENABLED not true)"
  fi
fi
# hosted app (openspec add-hosted-app): /pricing/, /docs/cloud/, their sidebar entries and
# llms lines, the landing section and links, and the audit report's "Track this page
# weekly" hook ship only when built with PUBLIC_APP_ENABLED=true (app live)
APP_SIGNUP='https://app.egeoagents.com/signup?utm_source=egeoagents'
P="$DIST/pricing/index.html"
C="$DIST/docs/cloud/index.html"
T="$DIST/terms/index.html"
V="$DIST/privacy/index.html"
K="$DIST/compare/ai-visibility-trackers/index.html"
if [ "${PUBLIC_APP_ENABLED:-}" = "true" ]; then
  check "$P" "pricing page built (PUBLIC_APP_ENABLED=true)"
  check "$C" "hosted app docs page built (PUBLIC_APP_ENABLED=true)"
  for path in /pricing/ /docs/cloud/; do
    grep_check "https://egeoagents.com$path" "$DIST/llms.txt" "llms.txt lists $path"
    grep_check "https://egeoagents.com$path" "$DIST/llms-full.txt" "llms-full.txt lists $path"
    grep_check "<loc>https://egeoagents.com$path</loc>" "$DIST/sitemap-0.xml" "sitemap lists $path"
    grep_check "href=\"$path\"" "$DIST/docs/getting-started/index.html" "sidebar links $path"
    grep_check "href=\"$path\"" "$DIST/index.html" "landing links $path"
  done
  grep_check 'id="pro"' "$DIST/index.html" "landing hosted app section present"
  grep_check "href=\"$APP_SIGNUP&amp;utm_medium=landing" "$DIST/index.html" "landing signup link carries UTM"
  grep_check "data-app-signup=\"$APP_SIGNUP&amp;utm_medium=url_audit" "$DIST/index.html" "audit report gets the signup URL for 'Track this page weekly'"
  grep_check "href=\"$APP_SIGNUP&amp;utm_medium=pricing" "$P" "pricing signup link carries UTM"
  grep_check "href=\"$APP_SIGNUP&amp;utm_medium=docs" "$C" "hosted app docs signup link carries UTM"
  grep_check '"@type": "Product"' "$P" "Product JSON-LD on /pricing/"
  grep_check '"price": "29.00"' "$P" "founding price in the Offer JSON-LD"
  grep_check '"@type": "FAQPage"' "$P" "FAQPage JSON-LD on /pricing/"
  for text in '\$29/month' '\$49/month' 'first 100 customers' 'id="what-does-via-api-mean"' 'id="what-counts-as-a-citation-and-what-as-a-mention"' 'id="why-weekly-and-not-daily"' 'customer portal' 'pip install egeo' 'deploy/cloud/'; do
    grep_check "$text" "$P" "/pricing/ has: ${text//\\/}"
  done
  for text in 'Being launched' '/mcp' 'deploy/cloud/' 'billing is off' 'email link'; do
    grep_check "$text" "$C" "/docs/cloud/ has: $text"
  done
  # terms of service and privacy policy (task 9.3): built, linked from /pricing/, and
  # approved: the owner fills every [FILL: ...] and removes the draft notice before launch
  check "$T" "terms of service built (PUBLIC_APP_ENABLED=true)"
  check "$V" "privacy policy built (PUBLIC_APP_ENABLED=true)"
  for path in /terms/ /privacy/; do
    grep_check "<loc>https://egeoagents.com$path</loc>" "$DIST/sitemap-0.xml" "sitemap lists $path"
    grep_check "href=\"$path\"" "$P" "/pricing/ links $path"
  done
  for text in 'egeo_session' 'Stripe' 'Perplexity' 'GoAnyAPI' 'TypeSafe' '14 backups' 'Download all your data'; do
    grep_check "$text" "$V" "/privacy/ has: $text"
  done
  for text in 'customer portal' '7 days' 'observational' 'MIT license'; do
    grep_check "$text" "$T" "/terms/ has: $text"
  done
  # hosted trackers comparison (task 9.4) and the hosted-app notes on the existing compare pages
  check "$K" "hosted trackers comparison built (PUBLIC_APP_ENABLED=true)"
  grep_check "href=\"/compare/ai-visibility-trackers/\"" "$P" "/pricing/ links /compare/ai-visibility-trackers/"
  grep_check "<loc>https://egeoagents.com/compare/ai-visibility-trackers/</loc>" "$DIST/sitemap-0.xml" "sitemap lists /compare/ai-visibility-trackers/"
  grep_check "https://egeoagents.com/compare/ai-visibility-trackers/" "$DIST/llms.txt" "llms.txt lists /compare/ai-visibility-trackers/"
  grep_check 'href="/compare/ai-visibility-trackers/"' "$DIST/docs/getting-started/index.html" "sidebar links /compare/ai-visibility-trackers/"
  for page in guides/track-ai-citations compare/geo-tools-2026 compare/e-geo-vs-geo-optimizer-skill; do
    grep_check 'href="/compare/ai-visibility-trackers/"' "$DIST/$page/index.html" "/$page/ links the hosted trackers comparison"
  done
  for text in 'Last verified' 'Otterly' 'Peec AI' 'Semrush' 'OpenSEO' 'Elmo' 'observational' 'weekly'; do
    grep_check "$text" "$K" "/compare/ai-visibility-trackers/ has: $text"
  done
  if grep -qE '\[FILL|Draft for the owner' "$T" "$V" 2>/dev/null; then
    echo "FAIL  /terms/ or /privacy/ still has [FILL: ...] placeholders or the draft notice: the owner must approve the text before PUBLIC_APP_ENABLED=true"
    fail=1
  else
    echo "PASS  /terms/ and /privacy/ have no placeholders or draft notice"
  fi
  if [ "${PUBLIC_AUDIT_ENABLED:-}" = "true" ]; then
    if grep -q 'Track this page weekly' "$DIST/index.html" "$DIST"/_astro/*.js 2>/dev/null; then
      echo "PASS  audit report script renders 'Track this page weekly'"
    else
      echo "FAIL  audit report script lacks 'Track this page weekly'"
      fail=1
    fi
  fi
  # honest copy: no invented urgency, superlatives or social proof on the new pages
  copy_ok=1
  for page in "$P" "$C" "$K"; do
    for word in 'limited time' 'act now' 'hurry' 'spots left' 'only a few' 'industry-leading' 'best-in-class' 'world-class' 'trusted by' 'guaranteed'; do
      if grep -qi "$word" "$page" 2>/dev/null; then
        echo "FAIL  '$word' found in ${page#"$DIST"}"
        copy_ok=0
        fail=1
      fi
    done
  done
  [ "$copy_ok" -eq 1 ] && echo "PASS  no invented urgency or unbacked superlatives on /pricing/, /docs/cloud/ and /compare/ai-visibility-trackers/"
  if command -v python3 >/dev/null 2>&1; then
    if python3 - "$P" "$C" "$K" <<'PY'
import json, re, sys
for path in sys.argv[1:]:
    html = open(path, encoding="utf-8").read()
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    assert blocks, f"no JSON-LD in {path}"
    for b in blocks:
        json.loads(b)
PY
    then
      echo "PASS  JSON-LD on /pricing/, /docs/cloud/ and /compare/ai-visibility-trackers/ parses"
    else
      echo "FAIL  JSON-LD on /pricing/ or /docs/cloud/ does not parse"
      fail=1
    fi
  fi
else
  if [ -e "$P" ] || [ -e "$C" ] || [ -e "$T" ] || [ -e "$V" ] || [ -e "$K" ]; then
    echo "FAIL  an app page (/pricing/, /docs/cloud/, /terms/, /privacy/, /compare/ai-visibility-trackers/) built although PUBLIC_APP_ENABLED is not true"
    fail=1
  else
    echo "PASS  /pricing/, /docs/cloud/, /terms/, /privacy/ and /compare/ai-visibility-trackers/ left out (PUBLIC_APP_ENABLED not true)"
  fi
  # any built file: pages, sidebar, llms.txt, llms-full.txt, sitemap, scripts
  if grep -rqE 'egeoagents\.com/(pricing|docs/cloud|terms|privacy|compare/ai-visibility-trackers)/|href="/(pricing|docs/cloud|terms|privacy|compare/ai-visibility-trackers)/' "$DIST"; then
    echo "FAIL  link, sidebar entry, sitemap or llms line for an app page built although PUBLIC_APP_ENABLED is not true"
    fail=1
  else
    echo "PASS  no link, sidebar entry, sitemap or llms line for any app page (PUBLIC_APP_ENABLED not true)"
  fi
  if grep -rq 'app\.egeoagents\.com' "$DIST"; then
    echo "FAIL  link to app.egeoagents.com built although PUBLIC_APP_ENABLED is not true"
    fail=1
  else
    echo "PASS  no link to app.egeoagents.com (PUBLIC_APP_ENABLED not true)"
  fi
  if grep -qE 'id="pro"|data-app-signup' "$DIST/index.html"; then
    echo "FAIL  landing hosted app section or audit signup hook built although PUBLIC_APP_ENABLED is not true"
    fail=1
  else
    echo "PASS  no landing hosted app section or audit signup hook (PUBLIC_APP_ENABLED not true)"
  fi
fi
for link in /docs/how-it-works/ /research/ /guides/track-ai-citations/; do
  grep_check "href=\"$link\"" "$DIST/index.html" "landing links to $link"
done

# social/SEO tags on every page listed in the sitemap, and sitemap completeness
check "$DIST/og-image.png" "og-image.png present"
sm_count=0
for loc in $(grep -o '<loc>[^<]*</loc>' "$DIST/sitemap-0.xml" | sed 's/<[^>]*>//g'); do
  sm_count=$((sm_count + 1))
  path="${loc#https://egeoagents.com}"
  page="$DIST${path}index.html"
  for tag in 'rel="canonical"' 'name="description"' 'property="og:image" content="https://egeoagents.com/og-image.png"' 'name="twitter:card" content="summary_large_image"' 'name="twitter:image"'; do
    if grep -q "$tag" "$page" 2>/dev/null; then
      :
    else
      echo "FAIL  $path missing $tag"
      fail=1
    fi
  done
done
html_count=$(find "$DIST" -name index.html -not -path "$DIST/pagefind/*" | wc -l)
if [ "$sm_count" -eq "$html_count" ]; then
  echo "PASS  sitemap lists all $html_count built pages; each has canonical, description, og:image, twitter:card"
else
  echo "FAIL  sitemap has $sm_count URLs but $html_count pages were built"
  fail=1
fi

# docs CTA — star/pip on every docs page; audit offer only on marketer-facing pages
G="$DIST/guides/rank-in-chatgpt-search/index.html"
D="$DIST/docs/getting-started/index.html"
grep_check 'id="egeo-cta"' "$G" "docs CTA on guides page"
grep_check 'id="egeo-cta"' "$D" "docs CTA on docs page"
grep_check 'pip install egeo' "$G" "pip install in docs CTA"
grep_check 'data-cta-stars' "$G" "live star count hook in docs CTA"
grep_check 'buy.stripe.com/dRm5kD7CrcPs8ILaco3Ru0j?utm_source=egeoagents' "$G" "audit CTA with UTM on guides page"
grep_check 'buy.stripe.com/dRm5kD7CrcPs8ILaco3Ru0j?utm_source=egeoagents' "$DIST/index.html" "landing audit link carries UTM"
if grep -q 'buy.stripe.com' "$D" 2>/dev/null; then
  echo "FAIL  audit CTA shown on developer docs page"
  fail=1
else
  echo "PASS  no audit CTA on developer docs page"
fi

# hero motion graphic (citation field) — persistent animation, not one-shot reveal
grep_check 'id="citation-field"' "$DIST/index.html" "hero motion root #citation-field present"
grep_check '<svg' "$DIST/index.html" "inline SVG graphic present"
grep_check 'data-motion-loop' "$DIST/index.html" "animation implementation marker (data-motion-loop)"
grep_check 'requestAnimationFrame(frame)' "$DIST/index.html" "persistent requestAnimationFrame loop in index.html"
grep_check 'prefers-reduced-motion' "$DIST/index.html" "prefers-reduced-motion handling in index.html"
grep_check 'visibilitychange' "$DIST/index.html" "visibilitychange pause/resume handling in index.html"
grep_check 'id="cite-route"' "$DIST/index.html" "chartreuse citation signal path present"
grep_check 'id="answer-node"' "$DIST/index.html" "answer node present in citation field"

# scroll polish — progressive enhancement, never content hidden by default
grep_check 'scroll-reveal' "$DIST/index.html" "scroll-reveal enhancement present"
grep_check 'sr-in' "$DIST/index.html" "scroll-reveal in-view state class present"
grep_check 'IntersectionObserver' "$DIST/index.html" "IntersectionObserver-driven reveal in index.html"

# answer-engine rail — vendored SVG brand marks, honestly labelled
grep_check 'id="engine-rail"' "$DIST/index.html" "answer-engine rail present"
grep_check 'the surfaces where sources get named' "$DIST/index.html" "engine rail labelled honestly"
grep_check 'rail-track' "$DIST/index.html" "engine rail marquee track present"
grep_check 'aria-label="ChatGPT"' "$DIST/index.html" "ChatGPT mark accessible label present"
grep_check 'aria-label="Perplexity"' "$DIST/index.html" "Perplexity mark accessible label present"
grep_check 'aria-label="Gemini"' "$DIST/index.html" "Gemini mark accessible label present"
grep_check 'aria-label="Claude"' "$DIST/index.html" "Claude mark accessible label present"
grep_check '<svg class="mark' "$DIST/index.html" "SVG brand marks present in rail"
if grep -q '<li>ChatGPT</li>' "$DIST/index.html" 2>/dev/null; then
  echo "FAIL  old plain-text-only rail items still present"
  fail=1
else
  echo "PASS  no old plain-text-only rail items"
fi
for word in partner "official integration" "supported platform"; do
  if grep -qi "$word" "$DIST/index.html" 2>/dev/null; then
    echo "FAIL  forbidden claim '$word' found in index.html"
    fail=1
  else
    echo "PASS  no '$word' claim in index.html"
  fi
done

if grep -qi 'terminal' "$DIST/index.html" 2>/dev/null; then
  echo "FAIL  forbidden string 'terminal' found in index.html"
  fail=1
else
  echo "PASS  no 'terminal' in index.html"
fi

# layout — no horizontal overflow at desktop and mobile viewports
CHROME_BIN="${CHROME_BIN:-}"
if [ -z "$CHROME_BIN" ]; then
  for c in google-chrome chromium chromium-browser; do
    if command -v "$c" >/dev/null 2>&1; then CHROME_BIN="$c"; break; fi
  done
fi
if [ -z "$CHROME_BIN" ]; then
  CHROME_BIN=$(ls "$HOME"/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell 2>/dev/null | sort | tail -1)
fi
if [ -n "$CHROME_BIN" ] && [ -x "$CHROME_BIN" ] && command -v python3 >/dev/null 2>&1; then
  SRV_PORT=4173
  python3 -m http.server "$SRV_PORT" --directory "$DIST" >/dev/null 2>&1 &
  SRV_PID=$!
  trap 'kill "$SRV_PID" 2>/dev/null' EXIT
  sleep 1
  cat > "$DIST/__overflow_check.html" <<HTML
<!doctype html><html><head><style>html,body{margin:0}iframe{border:0;width:100vw;height:100vh;display:block}</style></head>
<body><iframe src="index.html"></iframe>
<script>
  const f = document.querySelector('iframe');
  f.addEventListener('load', () => {
    setTimeout(() => {
      const d = f.contentDocument;
      const overflow = d.documentElement.scrollWidth > f.clientWidth;
      const marker = 'OVERFLOW-CHECK:' + (overflow
        ? 'BAD:' + d.documentElement.scrollWidth + '>' + f.clientWidth
        : 'OK');
      document.body.appendChild(document.createTextNode(marker));
    }, 500);
  });
</script></body></html>
HTML
  for vp in 1440,900 390,844; do
    OUT=$("$CHROME_BIN" --headless --disable-gpu --no-sandbox \
      --window-size="$vp" --hide-scrollbars --virtual-time-budget=5000 \
      --dump-dom "http://127.0.0.1:$SRV_PORT/__overflow_check.html" 2>/dev/null)
    if echo "$OUT" | grep -q 'OVERFLOW-CHECK:OK'; then
      echo "PASS  no horizontal overflow at ${vp/,/x}"
    elif echo "$OUT" | grep -q 'OVERFLOW-CHECK:BAD'; then
      echo "FAIL  horizontal overflow at ${vp/,/x} ($(echo "$OUT" | grep -o 'OVERFLOW-CHECK:BAD:[^<]*' | head -1))"
      fail=1
    else
      echo "FAIL  overflow probe did not report at ${vp/,/x}"
      fail=1
    fi
  done
  rm -f "$DIST/__overflow_check.html"
  kill "$SRV_PID" 2>/dev/null
else
  echo "WARN  no headless Chrome/Chromium found; skipped horizontal-overflow checks"
fi

if [ "$fail" -ne 0 ]; then
  echo "verify.sh: FAILED"
  exit 1
fi
echo "verify.sh: all checks passed"
