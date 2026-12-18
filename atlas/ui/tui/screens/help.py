"""Unified two-pane Help & Concept screen — Linear/Notion style reading layout."""

from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Key
from textual.widgets import Button, Markdown, Static, Tree
from textual.widgets.tree import TreeNode

from atlas.ui.guides.how_to_use import (
    CATEGORIES,
    SECTION_HELP_TOPICS,
    get_category_item_title,
    get_category_items,
)
from atlas.ui.tui.markdown_helpers import (
    category_item_to_markdown,
    category_overview_to_markdown,
    concept_chapter_to_markdown,
    section_help_to_markdown,
)
from atlas.ui.tui.screens.base import AtlasScreen, GradientScroll
from atlas.ui.tui.widgets import AtlasFooter, AtlasHeader
from atlas.ui.rendering.welcome import CONCEPT_CHAPTERS


class HelpScreen(AtlasScreen):
    """Unified Help & How to Use screen (contextual entry, full index, and Concept)."""

    BREADCRUMB = "Help & How to Use"

    BINDINGS = [
        Binding("d", "toggle_details", "Full Docs", show=False),
        Binding("n", "next_topic", "Next", show=False),
        Binding("p", "prev_topic", "Prev", show=False),
        Binding("b,escape", "go_back", "Back", show=False),
        Binding("w", "go_home", "Home", show=False),
        Binding("q", "quit_app", "Quit", show=False),
    ]

    def __init__(
        self,
        *,
        section_key: str | None = None,
        category_id: str | None = None,
        item_idx: int | None = None,
        concept_idx: int | None = None,
        origin_label: str = "Previous Screen",
    ) -> None:
        super().__init__()
        self._initial_section = section_key
        self._initial_category = category_id
        self._initial_item_idx = item_idx
        self._initial_concept_idx = concept_idx
        self._origin_label = origin_label
        self._show_details = False
        self._current_node_data: dict[str, Any] = {}
        self._ordered_leaf_data: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        crumb = f"Help · from {self._origin_label}"
        yield AtlasHeader(crumb, id="help-header")
        with Horizontal(classes="split-layout"):
            with Vertical(classes="sidebar-pane domain-paper"):
                yield Static("GUIDE INDEX", classes="sidebar-title")
                yield Tree("ATLAS Guide", id="help-tree")
            with GradientScroll(classes="content-pane", id="help-content-scroll"):
                with Vertical(classes="reading-column"):
                    with Horizontal(classes="toolbar-row"):
                        yield Button("Full Docs [D]", id="btn-toggle-docs", classes="primary-pill")
                        yield Button("← Prev", id="btn-prev-topic")
                        yield Button("Next →", id="btn-next-topic")
                        yield Button(f"← {self._origin_label}", id="btn-back-origin")
                    yield Static("", classes="toolbar-divider")
                    yield Markdown("", id="help-markdown")
        yield AtlasFooter([
            ("↑↓", "Index"),
            ("↵", "Open"),
            ("D", "Full Docs"),
            ("N/P", "Next/Prev"),
            ("C", "Concept"),
            ("B", f"Back to {self._origin_label}"),
            ("W", "Welcome"),
        ], id="help-footer")

    def on_mount(self) -> None:
        self._ensure_backdrop()
        self._populate_tree()
        self._select_initial_view()
        self.call_after_refresh(self._focus_tree)

    def on_screen_resume(self) -> None:
        self.refresh_view()
        self.call_after_refresh(self._focus_tree)

    def _focus_tree(self) -> None:
        try:
            self.query_one("#help-tree", Tree).focus(scroll_visible=False)
        except Exception:
            pass

    def _populate_tree(self) -> None:
        tree = self.query_one("#help-tree", Tree)
        tree.show_root = False
        tree.clear()
        self._ordered_leaf_data.clear()

        if self._initial_section and self._initial_section in SECTION_HELP_TOPICS:
            entry = SECTION_HELP_TOPICS[self._initial_section]
            sec_data = {"kind": "section", "section_key": self._initial_section}
            sec_node = tree.root.add(
                f"▸ {entry.get('short_title', entry['title'])}",
                data=sec_data,
                expand=True,
            )
            self._ordered_leaf_data.append(sec_data)
            for sub in entry.get("subtopics", []):
                if sub.get("target") == "concept":
                    sdata = {"kind": "concept", "concept_idx": 0}
                elif sub.get("item_idx") is not None:
                    sdata = {
                        "kind": "topic",
                        "category_id": str(sub["category"]),
                        "item_idx": int(sub["item_idx"]),
                    }
                else:
                    sdata = {"kind": "category", "category_id": str(sub["category"])}
                sec_node.add_leaf(f"{sub['key']}. {sub['label']}", data=sdata)

        for cat in CATEGORIES:
            cat_id = cat["id"]
            expand_cat = self._initial_category == cat_id
            cat_data = {"kind": "category", "category_id": cat_id}
            cat_node = tree.root.add(
                f"{cat['key']}. {cat['title']}",
                data=cat_data,
                expand=expand_cat,
            )
            items = get_category_items(cat_id)
            for idx, _item in enumerate(items):
                title = get_category_item_title(cat_id, idx)
                tdata = {"kind": "topic", "category_id": cat_id, "item_idx": idx}
                cat_node.add_leaf(f"{idx + 1}. {title}", data=tdata)
                self._ordered_leaf_data.append(tdata)

        concept_node = tree.root.add(
            "The Concept (Analogy)",
            data={"kind": "concept", "concept_idx": 0},
            expand=self._initial_concept_idx is not None,
        )
        for idx, chap in enumerate(CONCEPT_CHAPTERS):
            cdata = {"kind": "concept", "concept_idx": idx}
            concept_node.add_leaf(f"{chap['id']}. {chap['title']}", data=cdata)
            self._ordered_leaf_data.append(cdata)

    def _select_initial_view(self) -> None:
        if self._initial_section and self._initial_section in SECTION_HELP_TOPICS:
            self._show_payload({"kind": "section", "section_key": self._initial_section})
        elif self._initial_concept_idx is not None:
            self._show_payload({"kind": "concept", "concept_idx": self._initial_concept_idx})
        elif self._initial_category and self._initial_item_idx is not None:
            self._show_payload({
                "kind": "topic",
                "category_id": self._initial_category,
                "item_idx": self._initial_item_idx,
            })
        elif self._initial_category:
            self._show_payload({"kind": "category", "category_id": self._initial_category})
        else:
            self._show_payload({"kind": "category", "category_id": "getting_started"})

    def _show_payload(self, data: dict[str, Any], *, reset_details: bool = True) -> None:
        self._current_node_data = dict(data)
        if reset_details:
            self._show_details = False

        kind = data.get("kind")
        if kind == "section":
            md_text = section_help_to_markdown(
                str(data["section_key"]), show_details=self._show_details
            )
        elif kind == "topic":
            md_text = category_item_to_markdown(
                str(data["category_id"]),
                int(data["item_idx"]),
                show_details=self._show_details,
            )
        elif kind == "concept":
            md_text = concept_chapter_to_markdown(int(data.get("concept_idx", 0)))
        else:
            md_text = category_overview_to_markdown(str(data.get("category_id", "getting_started")))

        self.query_one("#help-markdown", Markdown).update(md_text)
        self.query_one("#help-content-scroll", VerticalScroll).scroll_home(animate=False)
        self._update_toolbar()

    def _update_toolbar(self) -> None:
        btn_docs = self.query_one("#btn-toggle-docs", Button)
        kind = self._current_node_data.get("kind")
        supports_details = kind in {"section", "topic"}
        btn_docs.display = supports_details
        btn_docs.label = "Hide Full Docs [D]" if self._show_details else "Full Docs [D]"

    def on_tree_node_selected(self, event: Tree.NodeSelected[Any]) -> None:
        node: TreeNode[Any] = event.node
        if isinstance(node.data, dict):
            self._show_payload(node.data)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "btn-toggle-docs":
            self.action_toggle_details()
        elif bid == "btn-prev-topic":
            self.action_prev_topic()
        elif bid == "btn-next-topic":
            self.action_next_topic()
        elif bid == "btn-back-origin":
            self.atlas_app.go_back()

    def action_toggle_details(self) -> None:
        if self._current_node_data.get("kind") in {"section", "topic"}:
            self._show_details = not self._show_details
            self._show_payload(self._current_node_data, reset_details=False)

    def _step_leaf(self, delta: int) -> None:
        if not self._ordered_leaf_data:
            return
        try:
            idx = self._ordered_leaf_data.index(self._current_node_data)
        except ValueError:
            idx = 0 if delta > 0 else len(self._ordered_leaf_data) - 1
        else:
            idx = max(0, min(len(self._ordered_leaf_data) - 1, idx + delta))
        self._show_payload(self._ordered_leaf_data[idx])

    def action_next_topic(self) -> None:
        self._step_leaf(1)

    def action_prev_topic(self) -> None:
        self._step_leaf(-1)

    def on_key(self, event: Key) -> None:
        if not event.character or not event.is_printable:
            return
        ch = event.character.upper()
        if ch == "C":
            event.stop()
            self._show_payload({"kind": "concept", "concept_idx": 0})
            return
        if self._current_node_data.get("kind") == "section" and ch.isdigit():
            sec_key = str(self._current_node_data["section_key"])
            entry = SECTION_HELP_TOPICS.get(sec_key, {})
            for sub in entry.get("subtopics", []):
                if str(sub["key"]) == ch:
                    event.stop()
                    if sub.get("target") == "concept":
                        self._show_payload({"kind": "concept", "concept_idx": 0})
                    elif sub.get("item_idx") is not None:
                        self._show_payload({
                            "kind": "topic",
                            "category_id": str(sub["category"]),
                            "item_idx": int(sub["item_idx"]),
                        })
                    else:
                        self._show_payload({"kind": "category", "category_id": str(sub["category"])})
                    return
