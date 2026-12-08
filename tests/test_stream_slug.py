"""Stream names for collector JSONL (shared by the collectors and `egeo loop decide`)."""
from __future__ import annotations

import re

import pytest

from egeo import decide, loop, workspace

# Slugs that existing workspaces already have on disk: they must never change.
UNCHANGED = {
    "GEO evaluation harness open source": "geo-evaluation-harness-open-source",
    "what is llms.txt": "what-is-llms-txt",
    "https://egeoagents.com/docs/evaluation/": "egeoagents-com-docs-evaluation",
    "optimización para motores generativos": "optimizaci-n-para-motores-generativos",
    "Ünïcödé façade crème brûlée": "n-c-d-fa-ade-cr-me-br-l-e",
    "": "untitled",
    "  ???  ": "untitled",
}


@pytest.mark.parametrize("value,expected", sorted(UNCHANGED.items()))
def test_ascii_and_latin_slugs_are_unchanged(value, expected):
    assert workspace.stream_slug(value) == expected


def test_non_latin_queries_get_distinct_stable_streams():
    a, b = workspace.stream_slug("生成式引擎优化"), workspace.stream_slug("搜索引擎优化")
    assert a != b and a != "untitled" and b != "untitled"
    assert re.fullmatch(r"q-[0-9a-f]{8}", a)
    assert workspace.stream_slug("生成式引擎优化") == a  # stable across calls
    assert workspace.stream_slug("  生成式引擎优化 ") == a  # same trimming as before


def test_mixed_query_does_not_collide_with_its_ascii_part():
    mixed = workspace.stream_slug("GEO 优化")
    assert mixed != workspace.stream_slug("GEO")
    assert re.fullmatch(r"geo-[0-9a-f]{8}", mixed)


def test_long_non_latin_query_stays_within_max_length():
    slug = workspace.stream_slug("generative engine optimization " * 5 + "优化")
    assert len(slug) <= 60 and re.search(r"-[0-9a-f]{8}$", slug)


def test_collectors_and_decide_use_the_same_name():
    common = loop.load_collector("serp").common
    for value in [*UNCHANGED, "生成式引擎优化", "GEO 优化", "поисковая оптимизация"]:
        assert common.slugify(value) == decide._stream_slug(value) == workspace.stream_slug(value)
