"""Clean HTML/webpage converter stripping navigation, scripts, and boilerplate."""

from __future__ import annotations

import re
from typing import Any, BinaryIO

from bs4 import BeautifulSoup, Tag
from markdownify import markdownify as html_to_markdown
from markitdown import DocumentConverter, DocumentConverterResult, StreamInfo

ACCEPTED_EXTENSIONS = (".html", ".htm", ".xhtml")
ACCEPTED_MIME_PREFIXES = ("text/html", "application/xhtml+xml")

_NOISE_TAGS = ("script", "style", "noscript", "svg", "iframe", "template")
_CHROME_TAGS = ("nav", "footer", "aside", "header")
_CHROME_ROLES = {"navigation", "banner", "contentinfo", "complementary"}


def _strip_noise(root: Tag) -> None:
    """Remove non-content elements such as scripts, navbars, and hidden blocks."""
    for tag in root.find_all(_NOISE_TAGS):
        tag.decompose()
    for tag in root.find_all(_CHROME_TAGS):
        tag.decompose()
    for tag in root.find_all(attrs={"role": True}):
        role = str(tag.get("role", "")).lower()
        if role in _CHROME_ROLES:
            tag.decompose()
    for tag in root.find_all(attrs={"aria-hidden": "true"}):
        tag.decompose()


def clean_html_to_markdown(html_text: str) -> tuple[str, str | None]:
    """Extract main readable content from HTML and convert to clean ATX Markdown."""
    soup = BeautifulSoup(html_text, "lxml")
    title = soup.title.get_text(" ", strip=True) if soup.title else None

    body = soup.body or soup
    raw_text_len = len(body.get_text(" ", strip=True))

    # Work on a fresh parse of body so we can fall back cleanly if stripping is too aggressive
    candidate_soup = BeautifulSoup(str(body), "lxml")
    for tag in candidate_soup.find_all(_NOISE_TAGS):
        tag.decompose()

    main_el = candidate_soup.find("main") or candidate_soup.find("article")
    if main_el is not None:
        main_text_len = len(main_el.get_text(" ", strip=True))
        if main_text_len >= 200 and (raw_text_len == 0 or main_text_len >= raw_text_len * 0.25):
            target: Tag = main_el
        else:
            target = candidate_soup
    else:
        target = candidate_soup

    # Strip chrome tags unless doing so removes nearly all content
    before_chrome_len = len(target.get_text(" ", strip=True))
    cleaned_soup = BeautifulSoup(str(target), "lxml")
    _strip_noise(cleaned_soup)
    after_chrome_len = len(cleaned_soup.get_text(" ", strip=True))

    chosen_html = (
        str(cleaned_soup)
        if before_chrome_len == 0 or after_chrome_len >= before_chrome_len * 0.15
        else str(target)
    )

    md = html_to_markdown(chosen_html, heading_style="ATX")
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    return md, title or None


class EnhancedHtmlConverter(DocumentConverter):
    """Converts generic HTML pages/files after stripping nav/footer/script clutter."""

    def accepts(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,
    ) -> bool:
        mimetype = (stream_info.mimetype or "").lower()
        extension = (stream_info.extension or "").lower()
        if extension in ACCEPTED_EXTENSIONS:
            return True
        return any(mimetype.startswith(prefix) for prefix in ACCEPTED_MIME_PREFIXES)

    def convert(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,
    ) -> DocumentConverterResult:
        encoding = stream_info.charset or "utf-8"
        raw_bytes = file_stream.read()
        html_text = raw_bytes.decode(encoding, errors="replace")
        md, title = clean_html_to_markdown(html_text)
        return DocumentConverterResult(markdown=md, title=title)
