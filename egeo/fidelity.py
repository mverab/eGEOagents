"""Deterministic fidelity rules for a rewritten section (section-mode ``fix-gaps``).

A rewrite may change wording, order and emphasis. It may NOT change facts. The rules:

- ``heading_changed``        : the first line is a heading in the original and differs in the rewrite
                               (compare the stripped first lines; if the original has no heading, skip).
- ``link_removed:<url>``     : a URL in the original is missing from the rewrite.
- ``link_added:<url>``       : a URL in the rewrite is not in the original.
- ``number_removed:<n>``     : a normalized number in the original is missing from the rewrite.
- ``number_added:<n>``       : a normalized number in the rewrite is not in the original.
- ``claim_added:<term>``     : a promotional or absolute claim term (``CLAIM_TERMS``) appears in the
                               rewrite and nowhere in the original. The terms include urgency and
                               scarcity phrases that assert a time or stock limit ("limited time",
                               "while supplies last", "por tiempo limitado"). "Best for ..." (intent
                               fit), calls to action ("Start today") and bare "now" / "today" /
                               "limited" are not claims. Terms only, never meaning: a new feature
                               such as "real-time" is not caught.
- ``table_rows_decreased``   : fewer table rows (lines whose stripped form starts with ``|``).
- ``code_block_changed``     : the tuple of fenced code blocks (exact text, in order) differs.
- ``too_short`` / ``too_long``: rewrite/original word ratio < min_ratio or > max_ratio. Only
                               checked when the original has >= 20 words.

Extraction details (tests depend on them):
- URLs: targets of Markdown links/images ``[text](URL)`` / ``![alt](URL)`` (URL = text up to the
  first whitespace or ``)``), autolinks ``<http...>``, and bare ``http://`` / ``https://`` URLs
  (stop at whitespace, ``)``, ``>``, ``]``, ``"`` or ``'``; strip trailing ``.,;:``).
- Numbers: tokens matched by ``_NUM`` in the text AFTER removing all URLs and all fenced code
  blocks and writing digits, ``%`` and Arabic separators of any script in ASCII (``٢٥٪``,
  ``２５％`` -> ``25%``). Digits right after a Latin letter are part of an identifier (``GPT4``);
  after a letter of any other script they are a number (``增长35%``; #101). Tokens are then
  reduced to a canonical value by :func:`canonical_number` (issue #62, reported by LuisMiSan).
  Comparison is by value, sign and ``%``, not by spelling:
  - a sign (``-``, ``−``, ``+``) counts only when it is not preceded by a digit or letter, so
    ``-8.7%`` is negative while ``8-10`` and ``2026-08-11`` stay positive parts;
  - both ``.`` and ``,`` present: the last one is the decimal separator
    (``1.234,50`` and ``1,234.50`` -> ``1234.5``);
  - thousands grouping that cannot be a decimal: commas (``1,185``, ``$1,234,567``, Indian
    ``1,00,000``) or two or more dot groups (``10.000.000``);
  - a single separator otherwise is decimal (``8,7`` and ``8.7`` -> ``8.7``; ``0,125`` ->
    ``0.125``). A single dot group (``1.185``) is ambiguous and is read as a decimal, so
    ``1.185`` -> ``1185`` is a violation: it catches a corrupted English decimal, at the cost
    of flagging the same value written the Spanish way. The gate prefers a false alarm to a
    silent miss (point raised in #104);
  - a plain integer is compared by value (``03`` -> ``3``);
  - anything else (``1,2,3``, version ``2.4.0``) keeps its digits and separators as written;
  - ``$``, ``€``, ``£`` are dropped and ``%`` is kept (``40`` and ``40%`` differ).
  Known limit: a comma followed by exactly three digits is read as thousands, so a Spanish
  ``1,185`` (one point one eight five) equals ``1185``. Reading it as a decimal would flag every
  English ``1,185`` -> ``1185``.
- Fenced code blocks: from an opening fence line (``` or ~~~) through its closing fence line, lines
  joined with ``\n`` and no trailing newline (e.g. ``"```bash\npip install x\n```"``).
- Heading line: the first line of the text if it matches ``^#{1,6}[ \t]``, else ``""``.
- Word count: :func:`egeo.sections.count_words`.

Violations are reported in this order: heading, links removed, links added, numbers removed,
numbers added, claims added, table rows, code blocks, length. Within a group, sort values alphabetically.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import FrozenSet, Tuple

MIN_RATIO = 0.8
MAX_RATIO = 1.6
MIN_WORDS_FOR_RATIO = 20


@dataclass(frozen=True)
class Invariants:
    heading_line: str
    links: FrozenSet[str]
    numbers: FrozenSet[str]
    claims: FrozenSet[str]
    table_rows: int
    code_blocks: Tuple[str, ...]
    word_count: int


@dataclass(frozen=True)
class FidelityResult:
    passed: bool
    violations: Tuple[str, ...]


import re as _re
from decimal import Decimal, InvalidOperation

from .sections import count_words

_MD_LINK = _re.compile(r"!?\[[^\]]*\]\(([^\s)]+)")
_AUTOLINK = _re.compile(r"<(https?://[^>\s]+)>")
_BARE = _re.compile(r"https?://[^\s)>\]\"']+")
_LATIN = r"A-Za-z\u00aa\u00ba\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u1e00-\u1eff"
# Runs on the output of _ascii_numbers. The sign's own lookbehind keeps "ב-25%" positive.
_NUM = _re.compile(rf"(?<![{_LATIN}0-9_.,])((?:(?<!\w)[-\u2212+])?)[$€£]?([0-9]+(?:[.,][0-9]+)*)(%?)")
_NUMBER_SIGNS = str.maketrans({"\u066a": "%", "\uff05": "%", "\u066b": ".", "\u066c": ","})
# Thousands grouping that cannot be a decimal: commas (1,185 / 1,234,567 / Indian 1,00,000),
# or two or more dot groups (10.000.000). A single dot group (1.185) is ambiguous and stays a
# decimal, so a corrupted English decimal (1.185 -> 1185) is caught. Leading digit 1-9, so
# 0,125 and 0.125 are decimals.
_THOUSANDS = _re.compile(r"[1-9]\d{0,2}(?:,\d{2,3})*,\d{3}|[1-9]\d{0,2}(?:\.\d{3}){2,}")

# Promotional or absolute claim terms (English and Spanish). Matched case-insensitively on whole
# words, in prose only (URLs and code blocks removed). A term is a violation only when the
# original has no match for it at all, so a page that already says "best" may keep saying it.
# Bare "leading" and "only" are left out on purpose ("leading to", "the only requirement").
_B = r"(?<![\w-])"
_E = r"(?![\w-])"
CLAIM_TERMS = (
    ("best", _B + r"best" + _E + r"(?!\s+for\b)"),
    ("#1", r"(?<![\w#])#\s?1(?!\d)"),
    ("number one", _B + r"(?:number|no\.)\s?(?:one|1)" + _E),
    ("leading", _B + r"(?:the|a|industry|market)[\s-]leading" + _E),
    ("top-rated", _B + r"top[\s-](?:rated|notch)" + _E),
    ("world-class", _B + r"world[\s-]class" + _E),
    ("ultimate", _B + r"ultimate" + _E),
    ("premier", _B + r"premier" + _E),
    ("unmatched", _B + r"(?:unmatched|unrivall?ed|unparall?eled|unbeatable|unbeaten)" + _E),
    ("guaranteed", _B + r"guarantee[sd]?" + _E),
    ("revolutionary", _B + r"(?:revolutionary|groundbreaking|game[\s-]changing)" + _E),
    ("cutting-edge", _B + r"(?:cutting[\s-]edge|state[\s-]of[\s-]the[\s-]art)" + _E),
    ("comprehensive", _B + r"comprehensive" + _E),
    ("award-winning", _B + r"award[\s-]winning" + _E),
    ("perfect", _B + r"perfect(?:ly)?" + _E),
    ("most", _B + r"most\s+(?:trusted|popular|advanced|powerful|reliable)" + _E),
    ("fastest", _B + r"(?:fastest|cheapest|easiest|smartest)" + _E),
    ("mejor", _B + r"(?:el|la|los|las)\s+mejor(?:es)?" + _E),
    ("líder", _B + r"l[ií]der(?:es)?" + _E),
    ("número uno", _B + r"n[uú]mero\s+uno" + _E),
    ("garantizado", _B + r"garantizad[oa]s?" + _E),
    ("revolucionario", _B + r"revolucionari[oa]s?" + _E),
    ("inigualable", _B + r"(?:inigualables?|insuperables?|incomparables?)" + _E),
    ("de vanguardia", _B + r"de\s+vanguardia" + _E),
    # Urgency and scarcity: an invented time or stock limit is a claim about the offer
    # (openspec update-fidelity-flag-added-urgency). Bare "now", "today", "soon", "limited" and
    # calls to action ("Start today", "Get started now") assert no limit and are left out.
    ("limited time", _B + r"limited[\s-]time" + _E),
    ("limited supply", _B + r"limited\s+(?:offer|availability|stock|supply|spots|seats|places)" + _E),
    ("act now", _B + r"act\s+(?:now|fast|quickly|today)" + _E),
    ("hurry", _B + r"hurry" + _E),
    ("while supplies last", _B + r"while\s+(?:(?:supplies|stocks?)\s+last|it\s+lasts)" + _E),
    ("last chance", _B + r"last\s+chance" + _E),
    ("ends soon", _B + r"(?:ends?|ending)\s+soon" + _E),
    ("today only", _B + r"(?:(?:today|tonight)\s+only|only\s+(?:today|tonight)(?!['’]s))" + _E),
    ("selling fast", _B + r"selling\s+(?:fast|out)" + _E),
    ("don't miss out", _B + r"(?:don['’]t|do\s+not)\s+miss\s+out" + _E),
    ("before it's too late", _B + r"before\s+it['’]?s\s+too\s+late" + _E),
    ("tiempo limitado", _B + r"tiempo\s+limitado" + _E),
    ("oferta limitada", _B + r"(?:oferta|plazas|unidades|disponibilidad|existencias)\s+limitadas?" + _E),
    ("últimas unidades", _B + r"[uú]ltimas\s+(?:unidades|plazas)" + _E),
    ("última oportunidad", _B + r"[uú]ltima\s+oportunidad" + _E),
    ("solo hoy", _B + r"s[oó]lo\s+(?:por\s+)?hoy" + _E),
    ("date prisa", _B + r"(?:d[aá]te\s+prisa|apres[uú]rate)" + _E),
    ("no te lo pierdas", _B + r"no\s+te\s+lo\s+pierdas" + _E),
    ("hasta agotar existencias", _B + r"hasta\s+agotar\s+(?:existencias|stock)" + _E),
    ("termina pronto", _B + r"(?:termina|acaba|finaliza)\s+pronto" + _E),
)
_CLAIM_RES = tuple((label, _re.compile(rx, _re.IGNORECASE)) for label, rx in CLAIM_TERMS)


def _code_blocks(text):
    blocks, cur, fence = [], [], None
    for line in text.split("\n"):
        st = line.strip()
        m = _re.match(r"^(`{3,}|~{3,})", st)
        if fence is None:
            if m:
                fence = m.group(1); cur = [line]
        else:
            cur.append(line)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and st == m.group(1):
                blocks.append("\n".join(cur)); cur, fence = [], None
    return tuple(blocks)


def _links(text):
    found = set(_MD_LINK.findall(text)) | set(_AUTOLINK.findall(text))
    for u in _BARE.findall(text):
        found.add(u.rstrip(".,;:"))
    return frozenset(found)


def _ascii_numbers(text: str) -> str:
    """Digits of every script, percent signs and Arabic separators, written in ASCII."""
    return _re.sub(r"\d", lambda m: str(int(m.group())), text).translate(_NUMBER_SIGNS)


def canonical_number(sign: str, body: str, percent: str = "") -> str:
    """Canonical key for one number token; see the module docstring for the rules."""
    if "." in body and "," in body:
        dec = "." if body.rfind(".") > body.rfind(",") else ","
        value = body.replace("," if dec == "." else ".", "").replace(dec, ".")
    elif _THOUSANDS.fullmatch(body):
        value = body.replace(".", "").replace(",", "")
    elif body.count(".") + body.count(",") == 1:
        value = body.replace(",", ".")
    elif body.isdigit():
        value = body  # "03" and "3" are the same value
    else:
        value = None
    if value is not None:
        try:
            text = format(Decimal(value).normalize(), "f")
        except InvalidOperation:
            text = body
    else:
        text = body
    negative = sign in ("-", "\u2212") and text.strip("0.") != ""
    return ("-" if negative else "") + text + percent


def extract_invariants(text: str) -> Invariants:
    first = text.split("\n", 1)[0]
    heading = first.strip() if _re.match(r"^#{1,6}[ \t]", first) else ""
    blocks = _code_blocks(text)
    prose = text
    for b in blocks:
        prose = prose.replace(b, " ")
    links = _links(prose)
    for u in sorted(links, key=len, reverse=True):
        prose = prose.replace(u, " ")
    numbers = frozenset(canonical_number(sign, body, pct) for sign, body, pct in _NUM.findall(_ascii_numbers(prose)))
    claims = frozenset(label for label, rx in _CLAIM_RES if rx.search(prose))
    rows = sum(1 for ln in text.split("\n") if ln.strip().startswith("|"))
    return Invariants(heading, links, numbers, claims, rows, blocks, count_words(text))


def check_fidelity(original: str, rewritten: str, *, min_ratio: float = MIN_RATIO, max_ratio: float = MAX_RATIO) -> FidelityResult:
    a, b = extract_invariants(original), extract_invariants(rewritten)
    v = []
    if a.heading_line and a.heading_line != b.heading_line:
        v.append("heading_changed")
    v += [f"link_removed:{u}" for u in sorted(a.links - b.links)]
    v += [f"link_added:{u}" for u in sorted(b.links - a.links)]
    v += [f"number_removed:{n}" for n in sorted(a.numbers - b.numbers)]
    v += [f"number_added:{n}" for n in sorted(b.numbers - a.numbers)]
    v += [f"claim_added:{c}" for c in sorted(b.claims - a.claims)]
    if b.table_rows < a.table_rows:
        v.append("table_rows_decreased")
    if a.code_blocks != b.code_blocks:
        v.append("code_block_changed")
    if a.word_count >= MIN_WORDS_FOR_RATIO:
        r = b.word_count / a.word_count
        if r < min_ratio:
            v.append("too_short")
        elif r > max_ratio:
            v.append("too_long")
    return FidelityResult(passed=not v, violations=tuple(v))
