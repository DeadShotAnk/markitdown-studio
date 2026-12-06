"""Combine multiple Markdown documents into one token-efficient master Markdown."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Mapping, Sequence

_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_HEADING_RE = re.compile(r"^(#{1,6})(\s+.+)$")
_HRULE_RE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
_EMPTY_IMAGE_RE = re.compile(r"!\[\s*\]\(\s*\)")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_TABLE_SEP_CELL_RE = re.compile(r"^(:?)-{2,}(:?)$")
_MULTI_SPACE_RE = re.compile(r"(?<=\S) {2,}")


@dataclass(slots=True)
class CombineResult:
    """Combined master Markdown along with character and token-saving metrics."""

    markdown: str
    doc_count: int
    raw_chars: int
    compact_chars: int
    raw_tokens_est: int
    compact_tokens_est: int
    saved_percent: float


def estimate_tokens(text: str) -> int:
    """Estimate LLM token count (~4 characters per token)."""
    if not text:
        return 0
    return max(1, round(len(text) / 4))


def _compact_table_row(line: str) -> str:
    """Strip padding spaces around table pipes and shorten separator dashes."""
    stripped = line.strip()
    has_leading = stripped.startswith("|")
    has_trailing = stripped.endswith("|")
    parts = stripped.strip("|").split("|")

    compact_cells: list[str] = []
    for cell in parts:
        c = re.sub(r" {2,}", " ", cell.strip())
        sep_match = _TABLE_SEP_CELL_RE.match(c)
        if sep_match:
            left_colon, right_colon = sep_match.groups()
            c = f"{left_colon}---{right_colon}"
        compact_cells.append(c)

    joined = "|".join(compact_cells)
    return f"{'|' if has_leading else ''}{joined}{'|' if has_trailing else ''}"


def compact_markdown_for_ai(text: str) -> str:
    """Reduce token overhead in Markdown without altering code blocks or meaning."""
    cleaned = _HTML_COMMENT_RE.sub("", text)
    cleaned = _EMPTY_IMAGE_RE.sub("", cleaned)

    lines = cleaned.splitlines()
    processed: list[str] = []
    in_fence = False
    fence_char = ""

    for raw_line in lines:
        fence_match = _FENCE_RE.match(raw_line)
        if fence_match:
            marker = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
            elif marker[0] == fence_char:
                in_fence = False
                fence_char = ""
            processed.append(raw_line.rstrip())
            continue

        if in_fence:
            processed.append(raw_line.rstrip())
            continue

        line = raw_line.rstrip()
        if not line.strip():
            processed.append("")
            continue

        if _HRULE_RE.match(line):
            continue

        if line.lstrip().startswith("|"):
            processed.append(_compact_table_row(line))
            continue

        line = _MULTI_SPACE_RE.sub(" ", line)
        processed.append(line)

    # Collapse blank lines: tighten consecutive list items and cap other gaps at one blank line
    final_lines: list[str] = []
    i = 0
    while i < len(processed):
        line = processed[i]
        if line == "":
            prev_is_list = bool(final_lines and _LIST_ITEM_RE.match(final_lines[-1]))
            j = i
            while j < len(processed) and processed[j] == "":
                j += 1
            next_is_list = bool(j < len(processed) and _LIST_ITEM_RE.match(processed[j]))
            if prev_is_list and next_is_list:
                i = j
                continue
            if final_lines and final_lines[-1] != "" and j < len(processed):
                final_lines.append("")
            i = j
            continue

        final_lines.append(line)
        i += 1

    return "\n".join(final_lines).strip()


def _min_heading_level(text: str) -> int | None:
    """Return the shallowest ATX heading level outside fenced code blocks."""
    min_level: int | None = None
    in_fence = False
    fence_char = ""

    for line in text.splitlines():
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
            elif marker[0] == fence_char:
                in_fence = False
                fence_char = ""
            continue
        if not in_fence:
            m = _HEADING_RE.match(line)
            if m:
                lvl = len(m.group(1))
                if min_level is None or lvl < min_level:
                    min_level = lvl
    return min_level


def shift_headings(text: str, levels: int = 1) -> str:
    """Demote Markdown ATX headings outside fenced code blocks so docs nest cleanly."""
    if levels <= 0:
        return text

    out: list[str] = []
    in_fence = False
    fence_char = ""

    for line in text.splitlines():
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
            elif marker[0] == fence_char:
                in_fence = False
                fence_char = ""
            out.append(line)
            continue

        if not in_fence:
            m = _HEADING_RE.match(line)
            if m:
                new_level = min(6, len(m.group(1)) + levels)
                out.append("#" * new_level + m.group(2))
                continue

        out.append(line)

    return "\n".join(out)


def _remove_repeated_edge_boilerplate(docs: list[str]) -> list[str]:
    """Strip identical header/footer lines repeated across most documents in a batch."""
    if len(docs) < 3:
        return docs

    first_lines: Counter[str] = Counter()
    last_lines: Counter[str] = Counter()

    for doc in docs:
        non_empty = [ln.strip() for ln in doc.splitlines() if ln.strip()]
        if not non_empty:
            continue
        first_lines[non_empty[0]] += 1
        last_lines[non_empty[-1]] += 1

    threshold = max(2, int(len(docs) * 0.6))
    repeated = {
        line
        for counter in (first_lines, last_lines)
        for line, count in counter.items()
        if count >= threshold
        and len(line) <= 90
        and not line.startswith("#")
        and not line.startswith("|")
        and not _LIST_ITEM_RE.match(line)
    }

    if not repeated:
        return docs

    seen_once: set[str] = set()
    cleaned_docs: list[str] = []
    for doc in docs:
        kept: list[str] = []
        for ln in doc.splitlines():
            stripped = ln.strip()
            if stripped in repeated:
                if stripped in seen_once:
                    continue
                seen_once.add(stripped)
            kept.append(ln)
        cleaned_docs.append("\n".join(kept).strip())

    return cleaned_docs


def combine_markdown_documents(
    items: Sequence[Mapping[str, str]],
    *,
    compact_for_ai: bool = True,
) -> CombineResult:
    """Combine multiple converted documents into a single master Markdown string."""
    valid_items = [
        {
            "name": str(item.get("name") or item.get("source") or f"Document {idx + 1}").strip(),
            "markdown": str(item.get("markdown") or "").strip(),
        }
        for idx, item in enumerate(items)
        if str(item.get("markdown") or "").strip()
    ]

    if not valid_items:
        return CombineResult(
            markdown="",
            doc_count=0,
            raw_chars=0,
            compact_chars=0,
            raw_tokens_est=0,
            compact_tokens_est=0,
            saved_percent=0.0,
        )

    raw_sections = [
        f"## [{idx + 1}] {entry['name']}\n\n{entry['markdown']}"
        for idx, entry in enumerate(valid_items)
    ]
    raw_combined = (
        f"# Combined Markdown ({len(valid_items)} "
        f"{'document' if len(valid_items) == 1 else 'documents'})\n\n"
        + "\n\n---\n\n".join(raw_sections)
    )
    raw_chars = len(raw_combined)

    if not compact_for_ai:
        raw_tok = estimate_tokens(raw_combined)
        return CombineResult(
            markdown=raw_combined,
            doc_count=len(valid_items),
            raw_chars=raw_chars,
            compact_chars=raw_chars,
            raw_tokens_est=raw_tok,
            compact_tokens_est=raw_tok,
            saved_percent=0.0,
        )

    compacted_bodies = [compact_markdown_for_ai(entry["markdown"]) for entry in valid_items]
    compacted_bodies = _remove_repeated_edge_boilerplate(compacted_bodies)

    sections: list[str] = []
    for idx, (entry, body) in enumerate(zip(valid_items, compacted_bodies), start=1):
        min_lvl = _min_heading_level(body)
        shift_by = max(0, 3 - min_lvl) if min_lvl is not None else 0
        nested_body = shift_headings(body, levels=shift_by)
        sections.append(f"## [{idx}] {entry['name']}\n{nested_body}")

    master_md = (
        f"# Combined Markdown ({len(valid_items)} "
        f"{'doc' if len(valid_items) == 1 else 'docs'})\n\n"
        + "\n\n".join(sections)
    ).strip()

    compact_chars = len(master_md)
    raw_tok = estimate_tokens(raw_combined)
    compact_tok = estimate_tokens(master_md)
    saved_pct = (
        round(max(0.0, (raw_chars - compact_chars) / raw_chars * 100.0), 1)
        if raw_chars > 0
        else 0.0
    )

    return CombineResult(
        markdown=master_md,
        doc_count=len(valid_items),
        raw_chars=raw_chars,
        compact_chars=compact_chars,
        raw_tokens_est=raw_tok,
        compact_tokens_est=compact_tok,
        saved_percent=saved_pct,
    )
