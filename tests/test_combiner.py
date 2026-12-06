"""Tests for the AI-compact master Markdown combiner."""

from __future__ import annotations

from markitdown_app.combiner import (
    combine_markdown_documents,
    compact_markdown_for_ai,
    shift_headings,
)


def test_compact_markdown_for_ai_compresses_whitespace_and_tables_safely() -> None:
    raw = (
        "<!-- metadata comment -->\n\n"
        "# Heading\n\n\n"
        "Paragraph   with    extra   spaces.\n\n"
        "---\n\n"
        "- Item one\n\n"
        "- Item two\n\n"
        "|  Provider  |  Notes  |\n"
        "|  --------  |  -----  |\n"
        "|  Groq      |  Fast   |\n\n"
        "```python\n"
        "# keep comment inside code\n"
        "x   =   1\n"
        "```\n"
    )
    compact = compact_markdown_for_ai(raw)
    assert "<!--" not in compact
    assert "\n---\n" not in compact
    assert "Paragraph with extra spaces." in compact
    assert "- Item one\n- Item two" in compact
    assert "|Provider|Notes|\n|---|---|\n|Groq|Fast|" in compact
    assert "# keep comment inside code\nx   =   1" in compact


def test_shift_headings_ignores_code_blocks() -> None:
    src = "# Top\n## Sub\n```bash\n# shell comment\n```"
    shifted = shift_headings(src, levels=1)
    assert "## Top" in shifted
    assert "### Sub" in shifted
    assert "# shell comment" in shifted


def test_combine_markdown_documents_deduplicates_boilerplate_and_reports_savings() -> None:
    docs = [
        {
            "name": "doc1.pdf",
            "markdown": "# Doc One\n\nBody    one.\n\nConfidential Footer 2026",
        },
        {
            "name": "doc2.pdf",
            "markdown": "# Doc Two\n\nBody    two.\n\nConfidential Footer 2026",
        },
        {
            "name": "doc3.pdf",
            "markdown": "# Doc Three\n\nBody    three.\n\nConfidential Footer 2026",
        },
    ]

    compact_res = combine_markdown_documents(docs, compact_for_ai=True)
    assert compact_res.doc_count == 3
    assert "## [1] doc1.pdf" in compact_res.markdown
    assert "## [2] doc2.pdf" in compact_res.markdown
    assert "## [3] doc3.pdf" in compact_res.markdown
    assert "### Doc One" in compact_res.markdown
    assert compact_res.markdown.count("Confidential Footer 2026") == 1
    assert compact_res.compact_chars < compact_res.raw_chars
    assert compact_res.saved_percent > 0

    raw_res = combine_markdown_documents(docs, compact_for_ai=False)
    assert raw_res.saved_percent == 0.0
    assert raw_res.markdown.count("Confidential Footer 2026") == 3
