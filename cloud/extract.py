"""Citations and mentions of tracked domains in one engine answer.

For a project domain and its competitors, :func:`analyze_answer` reports per
domain whether the answer **cited** it (a cited URL's host is the domain or a
subdomain of it), the 1-based **position** of its first cited URL, and whether
the answer text **mentions** it (one of its brand terms, or the domain itself,
as a case-insensitive whole word).

A missing answer (``status="missing"`` or ``None``) yields an analysis flagged
``missing`` with no per-domain results: a failed call says nothing about
whether a domain would have been cited, so :mod:`cloud.metrics` leaves it out
of every denominator and counts it separately.

Brand terms are never guessed from the domain (``apple.com`` does not make
"apple" a mention): pass them explicitly, either as a list for the project or
as a mapping ``{domain: [terms]}`` for any tracked domain.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Mapping, Optional, Sequence, Tuple, Union

from cloud.engines import EngineAnswer

BrandTerms = Union[Sequence[str], Mapping[str, Sequence[str]], None]


def normalize_domain(url_or_host: str) -> str:
    """Bare lower-case host: no scheme, credentials, port, path, query or leading ``www.``.

    ``"https://www.Example.com:443/pricing?x=1"`` → ``"example.com"``;
    ``"docs.example.com"`` → ``"docs.example.com"``; ``""`` → ``""``.
    """
    value = str(url_or_host or "").strip().lower()
    if "://" in value:
        value = value.split("://", 1)[1]
    elif value.startswith("//"):
        value = value[2:]
    value = re.split(r"[/?#\s]", value, maxsplit=1)[0]
    value = value.rsplit("@", 1)[-1]
    if value.startswith("["):  # IPv6 literal, keep it whole
        value = value.split("]", 1)[0] + "]"
    else:
        value = value.split(":", 1)[0]
    value = value.strip(".")
    return value[4:] if value.startswith("www.") else value


def domain_matches(host: str, domain: str) -> bool:
    """True when ``host`` is ``domain`` or one of its subdomains (both normalized first)."""
    host_n = normalize_domain(host)
    domain_n = normalize_domain(domain)
    if not host_n or not domain_n:
        return False
    return host_n == domain_n or host_n.endswith("." + domain_n)


def _word_pattern(term: str) -> "re.Pattern[str]":
    """Case-insensitive whole word: no letter, digit or underscore on either side."""
    return re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.IGNORECASE)


def _domain_pattern(domain: str) -> "re.Pattern[str]":
    """Case-insensitive whole domain in prose.

    Stricter than a word: no hyphen on either side and no ``.label`` after, so
    ``example.com`` matches in "see example.com." and "www.example.com" but
    not in "myexample.com", "my-example.com" or "example.com.au".
    """
    return re.compile(r"(?<![\w-])" + re.escape(domain) + r"(?![\w-]|\.\w)", re.IGNORECASE)


def mentions(text: str, terms: Iterable[str], domain: str = "") -> bool:
    """True when ``domain`` or any non-empty brand term appears in ``text`` as a whole word."""
    body = text or ""
    if domain and _domain_pattern(domain).search(body):
        return True
    for term in terms:
        clean = str(term or "").strip()
        if clean and _word_pattern(clean).search(body):
            return True
    return False


@dataclass(frozen=True)
class DomainResult:
    """One tracked domain in one answer."""

    domain: str
    is_project: bool
    cited: bool
    first_position: Optional[int]
    mentioned: bool

    @property
    def visible(self) -> bool:
        """Cited or mentioned."""
        return self.cited or self.mentioned


@dataclass(frozen=True)
class AnswerAnalysis:
    """Per-domain citations and mentions in one answer, or a missing answer."""

    engine: str
    prompt: str
    project_domain: str
    missing: bool
    error: Optional[str]
    cited_url_count: int
    results: Tuple[DomainResult, ...]

    def get(self, domain: str) -> Optional[DomainResult]:
        """The result for a tracked domain, or None (missing answer or untracked domain)."""
        key = normalize_domain(domain)
        for result in self.results:
            if result.domain == key:
                return result
        return None

    @property
    def project(self) -> Optional[DomainResult]:
        return self.get(self.project_domain)

    @property
    def domains(self) -> Tuple[str, ...]:
        return tuple(result.domain for result in self.results)


def _terms_for(domain: str, is_project: bool, brand_terms: BrandTerms) -> List[str]:
    """Brand terms that count as a mention of ``domain`` (the domain itself is matched separately)."""
    if brand_terms is None:
        return []
    if isinstance(brand_terms, str):
        return [brand_terms] if is_project else []
    if isinstance(brand_terms, Mapping):
        terms: List[str] = []
        for key, values in brand_terms.items():
            if normalize_domain(key) == domain:
                terms.extend([values] if isinstance(values, str) else list(values or ()))
        return terms
    return list(brand_terms) if is_project else []


def tracked_domains(project_domain: str, competitors: Iterable[str]) -> List[str]:
    """Normalized project domain first, then distinct competitors (empties dropped)."""
    ordered: List[str] = []
    for value in [project_domain, *list(competitors or ())]:
        domain = normalize_domain(value)
        if domain and domain not in ordered:
            ordered.append(domain)
    return ordered


def analyze_answer(
    answer: Optional[EngineAnswer],
    project_domain: str,
    competitors: Iterable[str] = (),
    brand_terms: BrandTerms = None,
) -> AnswerAnalysis:
    """Citations and mentions of the project and each competitor in ``answer``.

    ``brand_terms`` is either a sequence of terms for the project, or a
    mapping from any tracked domain to its terms. The domain itself always
    counts as a term.
    """
    project = normalize_domain(project_domain)
    if answer is None or answer.status != "ok":
        return AnswerAnalysis(
            engine=answer.engine if answer is not None else "",
            prompt=answer.prompt if answer is not None else "",
            project_domain=project,
            missing=True,
            error=(answer.error if answer is not None else None) or "no answer",
            cited_url_count=0,
            results=(),
        )

    hosts = [normalize_domain(url) for url in answer.cited_urls]
    results: List[DomainResult] = []
    for domain in tracked_domains(project, competitors):
        position: Optional[int] = None
        for index, host in enumerate(hosts, start=1):
            if domain_matches(host, domain):
                position = index
                break
        is_project = domain == project
        results.append(
            DomainResult(
                domain=domain,
                is_project=is_project,
                cited=position is not None,
                first_position=position,
                mentioned=mentions(answer.text, _terms_for(domain, is_project, brand_terms), domain),
            )
        )
    return AnswerAnalysis(
        engine=answer.engine,
        prompt=answer.prompt,
        project_domain=project,
        missing=False,
        error=None,
        cited_url_count=len(answer.cited_urls),
        results=tuple(results),
    )


def analyze_answers(
    answers: Iterable[Optional[EngineAnswer]],
    project_domain: str,
    competitors: Iterable[str] = (),
    brand_terms: BrandTerms = None,
) -> List[AnswerAnalysis]:
    """:func:`analyze_answer` over many answers with the same tracked domains."""
    competitor_list = list(competitors or ())
    return [analyze_answer(answer, project_domain, competitor_list, brand_terms) for answer in answers]


__all__: Sequence[str] = [
    "AnswerAnalysis",
    "BrandTerms",
    "DomainResult",
    "analyze_answer",
    "analyze_answers",
    "domain_matches",
    "mentions",
    "normalize_domain",
    "tracked_domains",
]

