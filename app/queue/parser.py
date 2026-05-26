"""Server-side JD page parser.

The extension can send rough client-side extractions, but server is
authoritative. Cheap heuristics first (selectolax site-specific selectors,
then readability fallback). No LLM call in the hot path.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlparse

from readability import Document
from selectolax.parser import HTMLParser

log = logging.getLogger(__name__)


@dataclass
class ParsedJD:
    company: str | None
    role_title: str | None
    location: str | None
    jd_text: str


def parse(*, url: str | None, page_html: str, hints: dict | None = None) -> ParsedJD:
    """Extract company / role / location / jd_text from a JD page.

    `hints` carries fields the extension extracted client-side. Hints win
    over heuristics when present and non-empty — the extension often has
    better context (e.g., LinkedIn's React tree).
    """
    hints = hints or {}
    host = _host(url) if url else ""

    if "linkedin.com" in host:
        parsed = _parse_linkedin(page_html)
    elif "greenhouse.io" in host:
        parsed = _parse_greenhouse(page_html)
    elif "lever.co" in host:
        parsed = _parse_lever(page_html)
    else:
        parsed = _parse_generic(page_html)

    return ParsedJD(
        company=hints.get("company") or parsed.company,
        role_title=hints.get("role_title") or parsed.role_title,
        location=hints.get("location") or parsed.location,
        jd_text=parsed.jd_text or hints.get("jd_text") or "",
    )


def _host(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except ValueError:
        return ""


# ---------- site-specific extractors ----------


def _parse_linkedin(html: str) -> ParsedJD:
    tree = HTMLParser(html)
    role = _first_text(
        tree,
        [
            "h1.top-card-layout__title",
            "h1.topcard__title",
            ".jobs-unified-top-card__job-title",
            "h1",
        ],
    )
    company = _first_text(
        tree,
        [
            ".topcard__org-name-link",
            ".jobs-unified-top-card__company-name a",
            ".jobs-unified-top-card__company-name",
            ".top-card-layout__second-subline a",
        ],
    )
    location = _first_text(
        tree,
        [
            ".topcard__flavor--bullet",
            ".jobs-unified-top-card__bullet",
            ".top-card-layout__second-subline span",
        ],
    )
    jd_text = _first_text(
        tree,
        [
            "div.show-more-less-html__markup",
            ".jobs-description-content__text",
            ".jobs-description__content",
        ],
        join_paragraphs=True,
    ) or _readability_fallback(html)
    return ParsedJD(company=company, role_title=role, location=location, jd_text=jd_text)


def _parse_greenhouse(html: str) -> ParsedJD:
    tree = HTMLParser(html)
    role = _first_text(tree, ["h1.app-title", "h1"])
    company = _first_text(tree, [".company-name", ".main-header__company"])
    location = _first_text(tree, [".location"])
    jd_text = _first_text(
        tree, ["#content", "div#main", ".job__description"], join_paragraphs=True
    ) or _readability_fallback(html)
    return ParsedJD(company=company, role_title=role, location=location, jd_text=jd_text)


def _parse_lever(html: str) -> ParsedJD:
    tree = HTMLParser(html)
    role = _first_text(tree, [".posting-headline h2", "h2"])
    company = _first_text(tree, [".main-header-logo img[alt]"])  # alt attr fallback
    location = _first_text(tree, [".posting-categories .location", ".sort-by-time"])
    jd_text = _first_text(
        tree, [".section-wrapper.page-full-width", ".posting"], join_paragraphs=True
    ) or _readability_fallback(html)
    return ParsedJD(company=company, role_title=role, location=location, jd_text=jd_text)


def _parse_generic(html: str) -> ParsedJD:
    tree = HTMLParser(html)
    role = _first_text(tree, ["h1"])
    return ParsedJD(
        company=None,
        role_title=role,
        location=None,
        jd_text=_readability_fallback(html),
    )


# ---------- helpers ----------


def _first_text(
    tree: HTMLParser, selectors: list[str], *, join_paragraphs: bool = False
) -> str | None:
    for sel in selectors:
        node = tree.css_first(sel)
        if node is None:
            continue
        if join_paragraphs:
            # collect all text-bearing descendants; preserve paragraph breaks.
            parts: list[str] = []
            for descendant in node.iter(include_text=True):
                txt = descendant.text(strip=True) if hasattr(descendant, "text") else ""
                if txt:
                    parts.append(txt)
            text = "\n".join(parts)
        else:
            text = node.text(strip=True)
        if text:
            return _clean(text)
    return None


def _readability_fallback(html: str) -> str:
    try:
        doc = Document(html)
        summary_html = doc.summary(html_partial=True)
        text = HTMLParser(summary_html).text(separator="\n", strip=True)
        return _clean(text)
    except Exception as exc:  # noqa: BLE001
        log.warning("readability fallback failed: %s", exc)
        return ""


_WS_RE = re.compile(r"[ \t]+")
_NL_RE = re.compile(r"\n{3,}")


def _clean(text: str) -> str:
    text = _WS_RE.sub(" ", text)
    text = _NL_RE.sub("\n\n", text)
    return text.strip()
