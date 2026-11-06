"""Unit tests for core/render/help — scopes, sections, merged key pairs, tab
ordering, filtering, column balancing and the markup. Plain pytest, no Textual app."""

import unittest

from rich.text import Text

from docksurf_py.core.render.help import (
    ACTION_SECTIONS,
    COMPOSE,
    CONTAINERS,
    GLOBAL,
    IMAGES,
    LOG_PANEL_ACTIONS,
    LOGS,
    NETWORKS,
    VOLUMES,
    HelpRow,
    HelpSection,
    apply_merges,
    balance_columns,
    display_key,
    is_destructive,
    layout_sections,
    row_section,
    scope_for,
    section_markup,
)
from docksurf_py.core.render.palette import TIDE_PALETTE as P
from docksurf_py.core.types import TabID
from docksurf_py.tui.actions.container import ContainerActionHandler
from docksurf_py.tui.app import DockSurfApp, help_rows


class DisplayKeyTests(unittest.TestCase):
    def test_names(self) -> None:
        self.assertEqual(display_key("plus"), "+")
        self.assertEqual(display_key("escape"), "esc")
        self.assertEqual(display_key("enter"), "⏎")
        self.assertEqual(display_key("ctrl+u"), "^u")
        self.assertEqual(display_key("ctrl+k"), "^k")

    def test_plain_keys_pass_through(self) -> None:
        for key in ("s", "S", "?", "/", "1", "[", "space", "Tab", "↑ / ↓"):
            self.assertEqual(display_key(key), key)


class ScopeForTests(unittest.TestCase):
    CONTAINER = frozenset({"stop_container", "follow_logs", "next_match"})
    PROJECT = frozenset({"compose_up", "stop_container"})
    TABS = {
        IMAGES: frozenset({"image_history"}),
        NETWORKS: frozenset({"network_connect"}),
    }

    def scope(self, action: str) -> str:
        return scope_for(action, self.CONTAINER, self.PROJECT, self.TABS)

    def test_each_scope(self) -> None:
        self.assertEqual(self.scope("compose_up"), COMPOSE)
        self.assertEqual(self.scope("follow_logs"), LOGS)
        self.assertEqual(self.scope("stop_container"), COMPOSE)  # project wins
        self.assertEqual(self.scope("image_history"), IMAGES)
        self.assertEqual(self.scope("network_connect"), NETWORKS)
        self.assertEqual(self.scope("refresh"), GLOBAL)

    def test_a_log_action_the_container_handler_lacks_is_not_a_log_key(self) -> None:
        self.assertEqual(scope_for("log_top", frozenset(), frozenset(), {}), GLOBAL)

    def test_container_actions_that_are_not_log_keys(self) -> None:
        self.assertEqual(
            scope_for("exec_container", frozenset({"exec_container"}), frozenset(), {}),
            CONTAINERS,
        )

    def test_every_log_panel_action_exists_on_the_container_handler(self) -> None:
        implemented = {
            name.removeprefix("action_")
            for name in vars(ContainerActionHandler)
            if name.startswith("action_")
        }
        self.assertEqual(LOG_PANEL_ACTIONS - implemented, set())


def _rows() -> list[HelpRow]:
    return [
        HelpRow("s", "Stop", CONTAINERS, "stop_container"),
        HelpRow("d", "Delete", GLOBAL, "delete"),
        HelpRow("r", "Refresh", GLOBAL, "refresh"),
        HelpRow("h", "Image history", IMAGES, "image_history"),
        HelpRow("b", "Compute size", VOLUMES, "volume_size"),
        HelpRow("v", "Connect", NETWORKS, "network_connect"),
        HelpRow("m", "Disconnect", NETWORKS, "network_disconnect"),
        HelpRow("ctrl+u", "Compose up", COMPOSE, "compose_up"),
        HelpRow("n", "Next match", LOGS, "next_match"),
        HelpRow("N", "Prev match", LOGS, "prev_match"),
        HelpRow("q", "Quit", GLOBAL, "quit"),
        HelpRow("1", "Containers tab", GLOBAL, "switch_tab_1"),
        HelpRow("2", "Images tab", GLOBAL, "switch_tab_2"),
        HelpRow("3", "Volumes tab", GLOBAL, "switch_tab_3"),
        HelpRow("4", "Networks tab", GLOBAL, "switch_tab_4"),
    ]


def _titles(sections: list[HelpSection]) -> list[str]:
    return [s.title for s in sections]


class SectionTests(unittest.TestCase):
    def test_scope_and_action_pick_the_section(self) -> None:
        rows = {r.action: row_section(r) for r in _rows()}
        self.assertEqual(rows["stop_container"], "containers")
        self.assertEqual(rows["compose_up"], "project")
        self.assertEqual(rows["next_match"], "logs")
        self.assertEqual(rows["delete"], "actions")
        self.assertEqual(rows["switch_tab_2"], "navigate")
        self.assertEqual(rows["quit"], "app")

    def test_destructive_actions(self) -> None:
        by_action = {r.action: is_destructive(r) for r in _rows()}
        self.assertTrue(by_action["delete"])
        self.assertFalse(by_action["stop_container"])


class MergeTests(unittest.TestCase):
    def test_pairs_collapse_into_one_row_at_the_first_position(self) -> None:
        merged = apply_merges(_rows())
        by_desc = {r.description: r for r in merged}
        self.assertEqual(by_desc["Jump to tab"].key, "1–4")
        pair = by_desc["Next / previous match"]
        self.assertEqual((pair.key, pair.extra_keys), ("n", ("N",)))
        self.assertEqual(by_desc["Connect / disconnect"].extra_keys, ("m",))
        self.assertNotIn("Prev match", by_desc)
        self.assertEqual(len(merged), len(_rows()) - 3 - 1 - 1)


class LayoutTests(unittest.TestCase):
    def test_active_tab_first_with_badge_and_others_collapsed(self) -> None:
        sections = layout_sections(_rows(), TabID.CONTAINERS)
        self.assertEqual(
            _titles(sections),
            [
                "CONTAINERS",
                "ON A PROJECT ROW",
                "NAVIGATE",
                "ACTIONS",
                "LOGS",
                "OTHER TABS",
                "APP",
            ],
        )
        self.assertEqual(sections[0].badge, "this tab")
        other = sections[5]
        self.assertEqual(
            list(zip((r.key for r in other.rows), other.hints)),
            [("h", "images"), ("b", "volumes"), ("v", "networks")],
        )

    def test_filter_matches_key_description_and_section(self) -> None:
        by_desc = layout_sections(_rows(), TabID.CONTAINERS, "delete")
        self.assertEqual([r.key for s in by_desc for r in s.rows], ["d"])
        by_key = layout_sections(_rows(), TabID.CONTAINERS, "ctrl")
        self.assertEqual(by_key, [])  # displayed as `^u`, not `ctrl+u`
        by_caret = layout_sections(_rows(), TabID.CONTAINERS, "^u")
        self.assertEqual([r.key for s in by_caret for r in s.rows], ["ctrl+u"])
        by_section = layout_sections(_rows(), TabID.CONTAINERS, "logs")
        self.assertEqual(_titles(by_section), ["LOGS"])
        both = layout_sections(_rows(), TabID.CONTAINERS, "next match")
        self.assertEqual(len([r for s in both for r in s.rows]), 1)


class BalanceTests(unittest.TestCase):
    @staticmethod
    def _section(n: int, name: str = "x") -> HelpSection:
        return HelpSection(name, tuple(HelpRow("k", "d", GLOBAL) for _ in range(n)))

    def test_cuts_keep_order_and_minimise_the_tallest_column(self) -> None:
        sections = [self._section(n, str(n)) for n in (10, 2, 2, 9, 3, 3)]
        columns = balance_columns(sections, 3)
        self.assertEqual(
            [s.title for col in columns for s in col],
            list("1022933"[:0]) or ["10", "2", "2", "9", "3", "3"],
        )
        heights = [sum(s.height for s in col) for col in columns]
        self.assertLessEqual(max(heights), 19)


class MarkupTests(unittest.TestCase):
    def test_section_lines_heading_rule_rows(self) -> None:
        section = HelpSection(
            "OTHER TABS",
            (
                HelpRow("h", "Image history", IMAGES),
                HelpRow("b", "Compute size", VOLUMES),
            ),
            hints=("images", "volumes"),
        )
        lines = Text.from_markup(section_markup(section, P, 3, 20)).plain.split("\n")
        self.assertEqual(lines[0], "OTHER TABS")
        self.assertEqual(lines[1], "─" * 20)
        self.assertEqual(lines[2].split(), ["h", "image", "history", "·", "images"])
        self.assertEqual(lines[2].index("image"), lines[3].index("compute"))

    def test_badge_and_danger_chip_carry_the_palette(self) -> None:
        section = HelpSection(
            "ACTIONS",
            (HelpRow("d", "Delete", GLOBAL, "delete"),),
            badge="this tab",
        )
        out = section_markup(section, P, 3, 10)
        self.assertIn(f"{P.background} on {P.accent}", out)  # the badge pill
        self.assertIn(f"bold {P.error} on", out)  # the danger chip


class CoverageTests(unittest.TestCase):
    def test_every_global_binding_has_an_explicit_section(self) -> None:
        for row in help_rows(DockSurfApp.BINDINGS):
            if row.scope == GLOBAL and row.action:
                self.assertIn(row.action, ACTION_SECTIONS, row)

    def test_the_destructive_keys_are_the_ones_that_ask_first(self) -> None:
        danger = {r.key for r in help_rows(DockSurfApp.BINDINGS) if is_destructive(r)}
        self.assertEqual(danger, {"d", "K", "ctrl+k", "P"})


if __name__ == "__main__":
    unittest.main()
