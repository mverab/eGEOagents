"""Contract tests for egeo.fidelity. Do not weaken; report if wrong."""
from __future__ import annotations

from egeo.fidelity import check_fidelity, extract_invariants

ORIGINAL = """## The landscape

geo-optimizer-skill has 895 stars and scores sites 0–100 across 47 methods ([repo](https://github.com/Auriti-Labs/geo-optimizer-skill)).
E-GEO had $1,185 in 40% of cases, see https://egeoagents.com/case-study/.

| Tool | Stars |
|---|---|
| E-GEO | 194 |

```bash
pip install egeo==2.1.0
```
"""


def test_extract_invariants() -> None:
    inv = extract_invariants(ORIGINAL)
    assert inv.heading_line == "## The landscape"
    assert inv.links == frozenset({
        "https://github.com/Auriti-Labs/geo-optimizer-skill",
        "https://egeoagents.com/case-study/",
    })
    # numbers come from prose/tables only: URLs and code blocks are excluded ("2.1.0" is in code)
    assert inv.numbers == frozenset({"895", "0", "100", "47", "1185", "40%", "194"})
    assert inv.table_rows == 3
    assert inv.code_blocks == ("```bash\npip install egeo==2.1.0\n```",)


def test_identical_passes() -> None:
    res = check_fidelity(ORIGINAL, ORIGINAL)
    assert res.passed and res.violations == ()


def test_reworded_text_passes() -> None:
    rewritten = ORIGINAL.replace(
        "geo-optimizer-skill has 895 stars and scores sites",
        "The most-starred tool here, geo-optimizer-skill (895 stars), scores sites",
    )
    assert check_fidelity(ORIGINAL, rewritten).passed


def test_each_violation_code() -> None:
    rewritten = (
        ORIGINAL.replace("## The landscape", "## A better landscape")
        .replace("([repo](https://github.com/Auriti-Labs/geo-optimizer-skill))", "")
        .replace("47 methods", "many methods")
        .replace("| E-GEO | 194 |\n", "")
        .replace("egeo==2.1.0", "egeo")
        + "\nSee https://new.example.com for 3x more.\n"
    )
    res = check_fidelity(ORIGINAL, rewritten)
    assert not res.passed
    assert res.violations == (
        "heading_changed",
        "link_removed:https://github.com/Auriti-Labs/geo-optimizer-skill",
        "link_added:https://new.example.com",
        "number_removed:194",
        "number_removed:47",
        "number_added:3",
        "table_rows_decreased",
        "code_block_changed",
    )


def test_length_ratio() -> None:
    long_original = "## H\n\n" + " ".join(f"word{i}" for i in range(40)) + "\n"
    too_short = "## H\n\n" + " ".join(f"word{i}" for i in range(10)) + "\n"
    too_long = "## H\n\n" + " ".join(f"word{i}" for i in range(80)) + "\n"
    assert check_fidelity(long_original, too_short).violations[-1] == "too_short"
    assert check_fidelity(long_original, too_long).violations[-1] == "too_long"


def test_ratio_not_checked_for_tiny_sections() -> None:
    assert check_fidelity("## H\n\nshort text\n", "## H\n\nshort text that is now clearly a lot longer than before\n").passed


def test_no_heading_in_original_skips_heading_rule() -> None:
    assert check_fidelity("plain intro text\n", "plain intro text, reworded\n").passed


# --------------------------------------------------------------------------- #
# Numbers compared by value, sign and percent (issue #62, reported by LuisMiSan)
# --------------------------------------------------------------------------- #
import pytest  # noqa: E402

from egeo.fidelity import canonical_number  # noqa: E402


@pytest.mark.parametrize(
    "original,rewrite,violations",
    [
        # decimal comma corrupted into a different value: was a silent pass
        ("La valoración media es 8,7 sobre 10.", "La valoración media es 87 sobre 10.",
         ("number_removed:8.7", "number_added:87")),
        # sign dropped: same figure, opposite meaning; was a silent pass
        ("Revenue dropped -8.7% versus last month.", "Revenue grew 8.7% versus last month.",
         ("number_removed:-8.7%", "number_added:8.7%")),
        ("Margin was −3 points.", "Margin was 3 points.", ("number_removed:-3", "number_added:3")),
        # European grouped decimal parsed as one number, not two
        ("Total 1.234,50 € hoy.", "Total 123450 € hoy.", ("number_removed:1234.5", "number_added:123450")),
        # percent is part of the claim
        ("Up 40% this year.", "Up 40 this year.", ("number_removed:40%", "number_added:40")),
        # a single dot group is a decimal: an English 1.185 rewritten as 1185 is corrupted
        ("It costs 1.185 euros.", "It costs 1185 euros.", ("number_removed:1.185", "number_added:1185")),
        # cases from #104
        ("87 de 10", "8,7 de 10", ("number_removed:87", "number_added:8.7")),
        ("un 12,50%", "un 1250%", ("number_removed:12.5%", "number_added:1250%")),
        ("0,125 €", "125 €", ("number_removed:0.125", "number_added:125")),
        ("1234,567 km", "1234567 km", ("number_removed:1234.567", "number_added:1234567")),
    ],
)
def test_changed_values_are_caught(original, rewrite, violations):
    result = check_fidelity(original, rewrite)
    assert not result.passed
    assert result.violations == violations


@pytest.mark.parametrize(
    "original,rewrite",
    [
        ("It costs $1,185.", "It costs 1185 dollars."),
        ("Total 1.234,50 € hoy.", "Total 1,234.50 € hoy."),
        ("Rated 8,7 of 10.", "Rated 8.7 of 10."),
        ("Rated 8.70 of 10.", "Rated 8.7 of 10."),
        ("Grew +5% in May.", "Grew 5% in May."),
        # hyphens inside ranges and dates are not minus signs
        ("Read pages 8-10, updated 12-03-2026.", "Read pages 8-10, updated 12-03-2026."),
        ("Read pages 8-10.", "Read pages 8 to 10."),
        ("Released 2026-08-11.", "Released 2026-8-11."),
        ("Population 10.000.000 people.", "Population 10000000 people."),
        # cases from #104
        ("1,000 users", "1000 users"),
        ("$1,234,567.89 raised", "$1234567.89 raised"),
        ("₹1,00,000 raised", "₹100000 raised"),
        ("In 2026, it had 10,000, up 5%", "It had 10000 in 2026, up 5%"),
    ],
)
def test_same_values_pass(original, rewrite):
    assert check_fidelity(original, rewrite).passed


def test_version_strings_keep_their_shape():
    result = check_fidelity("Version 2.4.0 ships today.", "Version 2.4 ships today.")
    assert result.violations == ("number_removed:2.4.0", "number_added:2.4")


@pytest.mark.parametrize(
    "sign,body,pct,expected",
    [
        ("", "1.185", "", "1.185"),
        ("", "1,00,000", "", "100000"),
        ("", "0,125", "", "0.125"),
        ("", "1,185", "", "1185"),
        ("", "10.000.000", "", "10000000"),
        ("", "1,234.50", "", "1234.5"),
        ("", "1.234,50", "", "1234.5"),
        ("", "8,7", "", "8.7"),
        ("", "3.5", "%", "3.5%"),
        ("-", "8.7", "%", "-8.7%"),
        ("-", "0", "", "0"),
        ("+", "5", "", "5"),
        ("", "1,2,3", "", "1,2,3"),
    ],
)
def test_canonical_number(sign, body, pct, expected):
    assert canonical_number(sign, body, pct) == expected


# --------------------------------------------------------------------------- #
# Added promotional or absolute claims (openspec update-fidelity-added-claims)
# --------------------------------------------------------------------------- #
from egeo.fidelity import CLAIM_TERMS  # noqa: E402


@pytest.mark.parametrize(
    "original,rewrite,violations",
    [
        # the example from #62
        ("## Clínica\nOfrecemos ortodoncia en Madrid.",
         "## Clínica\nSomos la mejor clínica de ortodoncia de Madrid.", ("claim_added:mejor",)),
        # what the product prompt added in the 2026-11-26 live run
        ("We help businesses understand their data.",
         "A comprehensive platform to understand your data.", ("claim_added:comprehensive",)),
        ("Analytics for teams.", "The industry-leading analytics for teams.", ("claim_added:leading",)),
        ("Analytics for teams.", "Rated #1 analytics with guaranteed results.",
         ("number_added:1", "claim_added:#1", "claim_added:guaranteed")),
        ("Analytics for teams.", "State-of-the-art, world-class analytics for teams.",
         ("claim_added:cutting-edge", "claim_added:world-class")),
        ("Herramienta para pymes.", "Herramienta líder, con resultados garantizados y de vanguardia.",
         ("claim_added:de vanguardia", "claim_added:garantizado", "claim_added:líder")),
    ],
)
def test_added_claims_are_violations(original, rewrite, violations):
    result = check_fidelity(original, rewrite)
    assert not result.passed
    assert result.violations == violations


@pytest.mark.parametrize(
    "original,rewrite",
    [
        ("Analytics for small teams.", "Best for small teams: analytics you can read."),  # intent line
        ("This is the best tool.", "The best tool, and the best value."),  # already claimed
        ("Steps leading to the result.", "The steps leading to the result."),  # not "a leading"
        ("The only requirement is Python.", "Python is the only requirement."),
        ("Bestow access to the best-effort queue.", "Bestow access to the best-effort queue."),
        ("Run `pip install best` first.\n\n```bash\npip install best\n```",
         "First run `pip install best`.\n\n```bash\npip install best\n```"),
    ],
)
def test_no_new_claim_passes(original, rewrite):
    assert check_fidelity(original, rewrite).passed


def test_claim_in_code_block_or_url_is_ignored():
    original = "See https://example.com/best-tools for details.\n\n```text\nthe ultimate config\n```"
    rewrite = "Details: https://example.com/best-tools.\n\n```text\nthe ultimate config\n```"
    assert check_fidelity(original, rewrite).passed


def test_claim_labels_are_unique():
    labels = [label for label, _ in CLAIM_TERMS]
    assert len(labels) == len(set(labels))


# Numbers and words outside the Latin script (reported by mlubbad in #101).

@pytest.mark.parametrize("original, rewrite, violations", [
    ("增长35% 今年", "增长53% 今年", ("number_removed:35%", "number_added:53%")),
    ("売上は120億円です", "売上は210億円です", ("number_removed:120", "number_added:210")),
    ("매출은35%증가", "매출은53%증가", ("number_removed:35%", "number_added:53%")),
    ("نمو و25% سنويا", "نمو و52% سنويا", ("number_removed:25%", "number_added:52%")),
    ("نمو بـ٢٥٪ سنويا", "نمو بـ٥٢٪ سنويا", ("number_removed:25%", "number_added:52%")),
    ("نمو ٢٥٪ سنويا", "نمو ٢٥ سنويا", ("number_removed:25%", "number_added:25")),
    ("增长 ３５％", "增长 ３５", ("number_removed:35%", "number_added:35")),
])
def test_changed_non_latin_numbers_are_caught(original, rewrite, violations):
    assert check_fidelity(original, rewrite).violations == violations


@pytest.mark.parametrize("original, rewrite", [
    ("نمو ٢٥٪ سنويا", "نمو 25% سنويا"),          # Arabic-Indic digits and percent sign
    ("رشد ۲۵٪ سالانه", "رشد 25% سالانه"),        # Persian digits
    ("वृद्धि २५% वर्ष", "वृद्धि 25% वर्ष"),            # Devanagari digits
    ("增长 ３５％", "增长 35%"),                  # fullwidth digits and percent sign
    ("السعر ١٬٢٣٤٫٥٠ ريال", "السعر 1,234.50 ريال"),  # Arabic separators
    ("عدد ١٬٢٣٤ مستخدم", "عدد 1234 مستخدم"),
    ("增长35%", "增长 35%"),                      # spacing is not a change
    ("ב-25% מהמקרים", "ב 25% מהמקרים"),           # a hyphen after a letter is not a minus sign
])
def test_same_non_latin_values_pass(original, rewrite):
    assert check_fidelity(original, rewrite).violations == ()


@pytest.mark.parametrize("text", ["GPT4 y B2B", "café5", "naïve7", "utf8_3"])
def test_digits_inside_latin_identifiers_are_not_numbers(text):
    assert extract_invariants(text).numbers == frozenset()


def test_removing_arabic_vowel_marks_is_not_a_length_change():
    vocalized = "مُحَمَّد كَتَبَ الدَّرْسَ " * 10
    plain = "محمد كتب الدرس " * 10
    assert check_fidelity(vocalized, plain).violations == ()


# Invented urgency and scarcity (openspec update-fidelity-flag-added-urgency).

URGENCY_BASE = "Acme syncs your calendars."


@pytest.mark.parametrize("added, label", [
    ("Limited time offer!", "limited time"),
    ("A limited-time price.", "limited time"),
    ("Limited availability.", "limited supply"),
    ("Only limited seats.", "limited supply"),
    ("Act now.", "act now"),
    ("Act fast to save.", "act now"),
    ("Hurry!", "hurry"),
    ("Available while supplies last.", "while supplies last"),
    ("Yours while it lasts.", "while supplies last"),
    ("Last chance to join.", "last chance"),
    ("The offer ends soon.", "ends soon"),
    ("Ending soon.", "ends soon"),
    ("Today only.", "today only"),
    ("This price, only today.", "today only"),
    ("Selling fast.", "selling fast"),
    ("Don't miss out.", "don't miss out"),
    ("Don’t miss out.", "don't miss out"),  # typographic apostrophe
    ("Do not miss out.", "don't miss out"),
    ("Join before it's too late.", "before it's too late"),
    ("Oferta por tiempo limitado.", "tiempo limitado"),
    ("Plazas limitadas.", "oferta limitada"),
    ("Últimas unidades.", "últimas unidades"),
    ("Es tu última oportunidad.", "última oportunidad"),
    ("Solo hoy.", "solo hoy"),
    ("Sólo por hoy.", "solo hoy"),
    ("¡Date prisa!", "date prisa"),
    ("Apresúrate.", "date prisa"),
    ("No te lo pierdas.", "no te lo pierdas"),
    ("Hasta agotar existencias.", "hasta agotar existencias"),
    ("La promoción termina pronto.", "termina pronto"),
])
def test_added_urgency_is_a_claim(added, label):
    result = check_fidelity(URGENCY_BASE, f"{URGENCY_BASE} {added}")
    assert result.violations == (f"claim_added:{label}",)


@pytest.mark.parametrize("original, rewrite", [
    # A real deadline or stock limit already on the page may stay.
    ("The offer ends soon. Acme syncs calendars.", "Acme syncs calendars. The offer ends soon."),
    ("Seats are limited: limited seats for the beta.", "Limited seats for the beta."),
    ("Oferta por tiempo limitado en Acme.", "Acme: oferta por tiempo limitado."),
    # Calls to action and bare words assert no limit.
    (URGENCY_BASE, URGENCY_BASE + " Start today."),
    (URGENCY_BASE, URGENCY_BASE + " Get started now."),
    (URGENCY_BASE, URGENCY_BASE + " Sign up today for free."),
    (URGENCY_BASE, URGENCY_BASE + " Now with dark mode."),
    (URGENCY_BASE, URGENCY_BASE + " It is limited to five users."),
    (URGENCY_BASE, URGENCY_BASE + " See today's agenda at a glance."),
    (URGENCY_BASE, URGENCY_BASE + " We keep only today's events."),
    (URGENCY_BASE, URGENCY_BASE + " Updates ship soon."),
    (URGENCY_BASE, URGENCY_BASE + " There is no hurry-free mode."),  # "hurry-free" is not "hurry"
    (URGENCY_BASE, URGENCY_BASE + " Empieza hoy."),
    (URGENCY_BASE, URGENCY_BASE + " Ahora con modo oscuro."),
])
def test_no_invented_urgency_passes(original, rewrite):
    assert check_fidelity(original, rewrite).passed, check_fidelity(original, rewrite).violations


def test_urgency_in_code_block_or_url_is_ignored():
    original = "See https://example.com/limited-time-offer for details.\n\n```text\nhurry = true\n```"
    rewrite = "Details: https://example.com/limited-time-offer.\n\n```text\nhurry = true\n```"
    assert check_fidelity(original, rewrite).passed


def test_invented_stock_count_is_already_a_number_violation():
    result = check_fidelity(URGENCY_BASE, URGENCY_BASE + " Only 3 left.")
    assert result.violations == ("number_added:3",)
