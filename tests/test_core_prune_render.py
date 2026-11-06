"""Unit tests for core/render/prune — the Prune screen's markup builders.
Plain pytest, no Textual app."""

import unittest

from rich.console import Console
from rich.text import Text

from docksurf_py.core.models import DiskUsageEntry, SystemDf
from docksurf_py.core.render.palette import TIDE_PALETTE as P
from docksurf_py.core.render.prune import (
    BROWSE,
    CONFIRM,
    DONE,
    RUNNING,
    confirm_strip,
    footer_markup,
    result_strip,
    selected_strip,
    target_cells,
)
from docksurf_py.core.state.prune import (
    CONTAINERS,
    TARGET_BY_KEY,
    VOLUMES,
    PruneReport,
    PruneState,
    TargetResult,
    build_candidates,
)
from tests.test_core_prune import NOW, _df, _snapshot


def plain(markup_or_renderable, width: int = 120) -> str:
    if isinstance(markup_or_renderable, str):
        return Text.from_markup(markup_or_renderable).plain
    console = Console(width=width, record=True, color_system=None)
    console.print(markup_or_renderable)
    return console.export_text()


def _state(**kw) -> PruneState:
    return PruneState(
        build_candidates(_snapshot(), {"named_data": 300}, _df(), NOW), **kw
    )


class TestTargets(unittest.TestCase):
    def test_row_cells_for_a_safe_target(self) -> None:
        cells = target_cells(_state(), TARGET_BY_KEY[CONTAINERS], P)
        self.assertEqual(
            [plain(c) for c in cells],
            ["[x]", "Stopped containers", "1", "12.00B", "✓ safe"],
        )

    def test_partial_volumes_show_ticked_over_total_and_risk(self) -> None:
        cells = [plain(c) for c in target_cells(_state(), TARGET_BY_KEY[VOLUMES], P)]
        self.assertEqual(cells[0], "[-]")
        self.assertEqual(cells[2], "1/2")
        self.assertTrue(cells[3].startswith("≥ "))  # one size still unknown
        self.assertEqual(cells[4], "! data loss")


class TestStrips(unittest.TestCase):
    def test_selected_strip_lists_counts_and_estimate(self) -> None:
        strip = selected_strip(_state(), P)
        body = plain(strip.body, 160)
        self.assertIn("1 container", body)
        self.assertIn("2 cache entries", body)
        self.assertIn("1 volume (data)", body)
        self.assertIn("frees at least", body)
        self.assertEqual(strip.border, "warning")

    def test_confirm_strip_names_data_and_keys(self) -> None:
        strip = confirm_strip(_state(), P)
        body = plain(strip.body, 120)
        self.assertIn("1 volume with data", body)
        self.assertIn(" y  prune", body)
        self.assertEqual(strip.border, "error")

    def test_result_strip_headline_and_rows(self) -> None:
        ok = TargetResult(CONTAINERS, "Stopped containers", removed=13)
        bad = TargetResult(
            VOLUMES,
            "Orphaned volumes",
            removed=5,
            reclaimed_bytes=566 * 2**20,
            skipped=[("67f408f2deadbeef", "attached since preview")],
        )
        report = PruneReport([ok, bad], estimated_bytes=2**30, actual_bytes=2**29)
        df = SystemDf([DiskUsageEntry("Images", 3, 1, 100, 40)], 100, 40)
        strip = result_strip(report, df, P, 100)
        self.assertIn("reclaimed 512.00MB", plain(strip.title))
        self.assertIn("estimated 1.00GB", plain(strip.title))
        body = plain(strip.body, 140)
        self.assertIn("13 removed", body)
        self.assertIn("skipped: attached since preview", body)
        self.assertIn("images", body)  # the refreshed bars
        self.assertEqual(strip.border, "warning")  # something was skipped


class TestChrome(unittest.TestCase):
    def test_footer_per_mode(self) -> None:
        self.assertIn("prune selected", plain(footer_markup(BROWSE, True, P, 140)))
        self.assertIn("confirm_prune = on", plain(footer_markup(BROWSE, True, P, 140)))
        self.assertNotIn("confirm_prune", plain(footer_markup(BROWSE, True, P, 40)))
        self.assertIn(" y  prune", plain(footer_markup(CONFIRM, True, P, 80)))
        self.assertIn("pruning", plain(footer_markup(RUNNING, True, P, 80)))
        self.assertIn("prune again", plain(footer_markup(DONE, True, P, 80)))
