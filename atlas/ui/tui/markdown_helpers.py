"""Convert existing ATLAS guide & concept data structures into clean Markdown."""

from __future__ import annotations

from typing import Any

from atlas.ui.guides.how_to_use import (
    CATEGORY_MAP,
    SECTION_HELP_TOPICS,
    _extract_concise_lines,
    get_category_items,
)
from atlas.ui.rendering.welcome import CONCEPT_CHAPTERS


def _lines_to_markdown(lines: list[str]) -> str:
    """Format stored paragraph/bullet/key-value strings into crisp Markdown."""
    out: list[str] = []
    in_diagram = False
    for raw in lines:
        stripped = raw.strip()
        is_diagram_line = (
            stripped.startswith("+---")
            or stripped.startswith("|")
            or stripped in {"v", "^", "|"}
            or stripped.startswith("+===")
        )
        if is_diagram_line and not in_diagram:
            out.append("```text")
            in_diagram = True
        elif not is_diagram_line and in_diagram and stripped:
            out.append("```")
            in_diagram = False

        if in_diagram:
            out.append(raw.rstrip())
            continue

        if not stripped:
            out.append("")
        elif stripped.startswith("- "):
            out.append(f"- {stripped[2:]}")
        elif (
            ":" in raw
            and not raw.startswith(" ")
            and len(raw.split(":", 1)[0]) < 32
            and not stripped.endswith(":")
            and "://" not in raw.split(":", 1)[0]
        ):
            k, v = raw.split(":", 1)
            out.append(f"- **{k.strip()}:** {v.strip()}")
        elif stripped.endswith(":") and len(stripped) < 56:
            out.append(f"### {stripped[:-1]}")
        else:
            out.append(stripped)

    if in_diagram:
        out.append("```")
    return "\n".join(out).strip()


def section_help_to_markdown(help_key: str, *, show_details: bool = False) -> str:
    """Render a SECTION_HELP_TOPICS entry as clean Markdown."""
    entry = SECTION_HELP_TOPICS.get(help_key, SECTION_HELP_TOPICS["use_atlas"])
    parts: list[str] = [
        f"# {entry['title']}",
        f"*{entry['subtitle']}*",
        "",
        "## Summary",
        _lines_to_markdown(list(entry.get("summary", []))),
    ]

    subtopics = list(entry.get("subtopics", []))
    if subtopics:
        parts.extend(["", "## Related Topics (select in the left index or press 1..k)"])
        for sub in subtopics:
            parts.append(f"- **{sub['key']}.** {sub['label']}")

    if show_details:
        parts.extend([
            "",
            "## Full Documentation",
            _lines_to_markdown(list(entry.get("extended_docs", []))),
            "",
            "## References & Paths",
            _lines_to_markdown(list(entry.get("references", []))),
        ])
    else:
        parts.extend([
            "",
            "> Press **D** (or click **Show Full Docs**) to expand the operational guide and source paths.",
        ])
    return "\n".join(parts)


def category_overview_to_markdown(category_id: str) -> str:
    """Render a category overview from how_to_use.CATEGORIES as Markdown."""
    cat = CATEGORY_MAP.get(category_id)
    if not cat:
        return "# Category Not Found"
    items = get_category_items(category_id)
    parts: list[str] = [
        f"# {cat['title']}",
        f"*{cat['subtitle']}*",
        "",
        cat["description"],
        "",
        f"## Included Topics ({len(items)})",
    ]
    for idx, item in enumerate(items, 1):
        title = str(item.get("name") or item.get("display_name") or item.get("title") or f"Item {idx}")
        sub = str(item.get("role") or item.get("epistemic_role") or item.get("subtitle") or "")
        if sub:
            parts.append(f"- **{idx}. {title}** — {sub}")
        else:
            parts.append(f"- **{idx}. {title}**")
    return "\n".join(parts)


def category_item_to_markdown(
    category_id: str,
    item_idx: int,
    *,
    show_details: bool = False,
) -> str:
    """Render a single topic, component, or tool entry as clean Markdown."""
    items = get_category_items(category_id)
    if not (0 <= item_idx < len(items)):
        return "# Topic Not Found"
    item: dict[str, Any] = items[item_idx]

    if category_id == "components":
        title = str(item.get("name", "Component"))
        subtitle = f"{item.get('subsystem', '')} — {item.get('role', '')}"
    elif category_id == "tools":
        title = f"{item.get('display_name', 'Tool')} (`{item.get('tool_name', '')}`)"
        scopes = ", ".join(item.get("supported_scopes", []))
        subtitle = f"Action class: `{item.get('epistemic_role', '')}` · Scopes: {scopes}"
    else:
        title = str(item.get("title", "Topic"))
        subtitle = str(item.get("subtitle", ""))

    parts: list[str] = [f"# {title}"]
    if subtitle:
        parts.append(f"*{subtitle}*")

    if not show_details:
        summary_src = item.get("quick_summary") or _extract_concise_lines(
            item.get("level1_orientation", []), max_lines=3
        )
        usage_src = item.get("quick_usage") or _extract_concise_lines(
            item.get("level2_operational", []), max_lines=5
        )
        usage_clean = list(usage_src)
        while usage_clean and usage_clean[-1].strip().endswith(":"):
            usage_clean.pop()
        parts.extend([
            "",
            "## Quick Summary",
            _lines_to_markdown(list(summary_src)),
            "",
            "## Quick Usage",
            _lines_to_markdown(usage_clean),
            "",
            "> Press **D** (or click **Show Full Docs**) to expand full orientation, operational guide, and source references.",
        ])
    else:
        parts.extend([
            "",
            "## Full Documentation — Orientation",
            _lines_to_markdown(list(item.get("level1_orientation", []))),
            "",
            "## Full Documentation — Operational Guide",
            _lines_to_markdown(list(item.get("level2_operational", []))),
            "",
            "## Technical & Implementation References",
            _lines_to_markdown(list(item.get("level3_technical", []))),
        ])
    return "\n".join(parts)


def concept_chapter_to_markdown(chapter_idx: int) -> str:
    """Render one CONCEPT_CHAPTERS entry as clean Markdown."""
    if not (0 <= chapter_idx < len(CONCEPT_CHAPTERS)):
        chapter_idx = 0
    chap = CONCEPT_CHAPTERS[chapter_idx]
    quote = str(chap.get("thesis_quote", "")).strip()
    parts: list[str] = [
        f"# Chapter {chap['id']} of {len(CONCEPT_CHAPTERS)}: {chap['title']}",
        f"*{chap['subtitle']}*",
        "",
        "## Thesis Foundation",
        f"> {quote}",
        "",
        "## Explanation",
        _lines_to_markdown(list(chap.get("explanation", []))),
    ]
    return "\n".join(parts)
