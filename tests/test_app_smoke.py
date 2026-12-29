"""App smoke tests: the few things only the real, running app can get wrong —
key bindings firing, modals and focus, resize, stream start/stop. Everything
else is covered by the core unit tests. Real key presses and clicks, not direct
action calls, so a dead `@on` decorator or a wrong binding fails here.
Assertions run inside the `run_test()` block (teardown resets live state)."""

import threading
import time
import unittest
from dataclasses import replace

from textual.containers import Vertical
from textual.widgets import DataTable, TabbedContent

from docksurf_py.core.config import Config
from docksurf_py.core.connection import ConnectionState
from docksurf_py.core.models import (
    CommandResult,
    DiskUsageEntry,
    DockerSnapshot,
    Image,
    Network,
    NetworkEndpoint,
    SystemDf,
    Volume,
)
from docksurf_py.core.session import SessionState
from docksurf_py.core.state.logs import LOG_BUFFER_MAXLEN, LogBuffer
from docksurf_py.core.state.view import LayoutMode
from docksurf_py.core.types import LogLine, TabID
from docksurf_py.tui.app import DockSurfApp
from docksurf_py.tui.ids import (
    BOTTOM_BAR_ID,
    BTN_CANCEL_ID,
    BTN_CONFIRM_ID,
    BUILD_PROGRESS_VIEW_ID,
    CONFIRM_FORCE_CHECKBOX_ID,
    LIST_PANEL_ID,
    LOG_PANE_ID,
    LOG_PANE_VIEW_ID,
    PRUNE_PREVIEW_ID,
    PRUNE_TARGETS_ID,
    PULL_PROGRESS_VIEW_ID,
    SEARCH_BAR_ID,
    SIDE_COLUMN_ID,
    TOP_BAR_ID,
    TableID,
)
from docksurf_py.tui.widgets import (
    ConfirmDialog,
    HelpScreen,
    InspectScreen,
    LogPane,
    PruneScreen,
    SelectableRichLog,
    SystemDfScreen,
    WhaleScreen,
)
from docksurf_py.tui.widgets.build_progress_screen import BuildProgressScreen
from docksurf_py.tui.widgets.pull_progress_screen import PullProgressScreen
from tests.helpers import (
    _CONNECTED_STATE,
    EMPTY_SNAPSHOT,
    FakeEventStream,
    MockDockerService,
    wait_until,
)
from tests.test_compose import make_container


def _snapshot() -> DockerSnapshot:
    return DockerSnapshot(
        containers=[
            replace(make_container("web"), image_id="sha256:web"),
            replace(
                make_container("db", running=False),
                state="exited",
                status="Exited (0) 14 minutes ago",
                mounts=["pgdata"],
                networks=["backend"],
            ),
            make_container("solo"),
        ],
        images=[
            Image("sha256:web", "shop-web", "latest", 500, False, ["web"], ""),
            Image("sha256:idle", "idle", "1", 300, False, [], ""),
        ],
        volumes=[
            Volume("pgdata", "local", "/m", ["db"], {}),
            Volume("orphan", "local", "/m", [], {}),
        ],
        networks=[
            Network(
                "n1",
                "backend",
                "bridge",
                "",
                "",
                "local",
                [],
                endpoints=[NetworkEndpoint("db")],
            )
        ],
    )


def _app(**kw) -> tuple[DockSurfApp, MockDockerService]:
    svc = MockDockerService(_snapshot)
    return DockSurfApp(docker=svc, **kw), svc


async def _ready(app: DockSurfApp, pilot) -> DataTable:
    """Wait for the first snapshot and focus the Containers table."""
    await pilot.pause()
    await wait_until(lambda: bool(app._tables.rows.get(TabID.CONTAINERS)), 3.0)
    await pilot.pause()
    table = app.query_one(f"#{TableID.CONTAINERS}", DataTable)
    table.focus()
    return table


def _move_to(app: DockSurfApp, table: DataTable, name: str) -> None:
    rows = app._tables.rows[TabID.CONTAINERS]
    table.move_cursor(row=next(i for i, r in enumerate(rows) if r.name == name))


def _has(app: DockSurfApp, screen_type: type) -> bool:
    return any(isinstance(s, screen_type) for s in app.screen_stack)


class BootTests(unittest.IsolatedAsyncioTestCase):
    async def test_boots_wide(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            self.assertEqual(app._view.layout, LayoutMode.WIDE)
            self.assertEqual(table.row_count, 3)
            self.assertTrue(app.query_one(f"#{SIDE_COLUMN_ID}").display)
            self.assertIn("docksurf", str(app.query_one(f"#{TOP_BAR_ID}").content))

    async def test_boots_compact(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(80, 24)) as pilot:
            table = await _ready(app, pilot)
            self.assertEqual(app._view.layout, LayoutMode.COMPACT)
            self.assertEqual(table.row_count, 3)
            self.assertFalse(app.query_one(f"#{SIDE_COLUMN_ID}").display)
            bar = str(app.query_one(f"#{BOTTOM_BAR_ID}").content)
            self.assertEqual(len(bar.split("\n")), 2)


class NavigationTests(unittest.IsolatedAsyncioTestCase):
    async def test_number_keys_and_brackets_switch_every_tab(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            tabs = app.query_one(TabbedContent)
            for key, tab in (
                ("2", TabID.IMAGES),
                ("3", TabID.VOLUMES),
                ("4", TabID.NETWORKS),
                ("1", TabID.CONTAINERS),
            ):
                await pilot.press(key)
                await wait_until(lambda: tabs.active == tab, 2.0)
                entry = app._resource_registry[tab]
                table = app.query_one(f"#{entry.table_id}", DataTable)
                await wait_until(lambda: table.row_count > 0, 2.0)
            await pilot.press("right_square_bracket")
            await wait_until(lambda: tabs.active == TabID.IMAGES, 2.0)
            await pilot.press("left_square_bracket")
            await wait_until(lambda: tabs.active == TabID.CONTAINERS, 2.0)

    async def test_the_saved_tab_is_restored_and_its_table_is_focused(self) -> None:
        # Regression: an initial-focus selector used to focus the Containers
        # table, which made TabbedContent switch back to Containers.
        for tab in (TabID.IMAGES, TabID.VOLUMES, TabID.NETWORKS):
            app, _ = _app(session=SessionState(active_tab=tab.value))
            async with app.run_test(size=(160, 40)) as pilot:
                await pilot.pause()
                await wait_until(lambda: bool(app._tables.rows.get(tab)), 3.0)
                await pilot.pause(0.5)  # long enough for a late flip to land
                self.assertEqual(app.query_one(TabbedContent).active, tab)
                entry = app._resource_registry[tab]
                self.assertEqual(app.focused.id, entry.table_id)

    async def test_an_unknown_saved_tab_falls_back_to_containers(self) -> None:
        app, _ = _app(session=SessionState(active_tab="tab-gone"))
        async with app.run_test(size=(160, 40)) as pilot:
            await pilot.pause()
            self.assertEqual(app.query_one(TabbedContent).active, TabID.CONTAINERS)
            self.assertEqual(app.focused.id, TableID.CONTAINERS)

    async def test_filter_narrows_the_rows_and_escape_hands_focus_back(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            await pilot.press("slash")
            await pilot.press("w", "e", "b")
            await wait_until(lambda: table.row_count == 1, 2.0)
            await pilot.press("escape")
            await wait_until(lambda: table.has_focus, 2.0)
            self.assertEqual(table.row_count, 1)  # the query stays active
            search = app.query_one(f"#{SEARCH_BAR_ID}")
            search.value = ""
            await wait_until(lambda: table.row_count == 3, 2.0)

    async def test_theme_key_cycles_through_the_themes_and_back(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            seen = [app.theme]
            for _ in range(3):
                await pilot.press("M")
                await pilot.pause()
                seen.append(app.theme)
            self.assertEqual(seen[0], seen[3])
            self.assertEqual(len(set(seen[:3])), 3)
            self.assertEqual(table.row_count, 3)


class ActionTests(unittest.IsolatedAsyncioTestCase):
    async def test_s_stops_the_focused_container(self) -> None:
        app, svc = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            _move_to(app, table, "web")
            await pilot.pause()
            await pilot.press("s")
            await wait_until(lambda: ("stop_container", "web") in svc.calls, 3.0)

    async def test_delete_waits_for_confirmation(self) -> None:
        app, svc = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            _move_to(app, table, "db")
            await pilot.pause()

            await pilot.press("d")
            await wait_until(lambda: _has(app, ConfirmDialog), 2.0)
            await pilot.click(f"#{BTN_CANCEL_ID}")
            await wait_until(lambda: not _has(app, ConfirmDialog), 2.0)
            await pilot.pause(0.2)
            self.assertFalse(any(c[0] == "remove_container" for c in svc.calls))

            await pilot.press("d")
            await wait_until(lambda: _has(app, ConfirmDialog), 2.0)
            await pilot.click(f"#{BTN_CONFIRM_ID}")
            await wait_until(
                lambda: any(c[:2] == ("remove_container", "db") for c in svc.calls),
                3.0,
            )

    async def test_a_slow_delete_leaves_the_ui_free_and_refuses_a_second(
        self,
    ) -> None:
        app, svc = _app()
        release = threading.Event()
        removed: list[str] = []

        def slow_remove(container_id: str, force: bool = False) -> CommandResult:
            removed.append(container_id)
            release.wait(2.0)
            return CommandResult.success()

        svc.remove_container = slow_remove  # type: ignore[method-assign]
        async with app.run_test(size=(160, 40)) as pilot:
            await self._open_delete_dialog(app, pilot)
            started = time.monotonic()
            await pilot.press("y")
            await wait_until(lambda: removed == ["db"], 3.0)
            await pilot.press("d")
            await pilot.pause(0.2)
            self.assertLess(time.monotonic() - started, 1.5)
            self.assertFalse(_has(app, ConfirmDialog))
            release.set()
            await wait_until(
                lambda: any("Removed" in n.message for n in app._notifications), 3.0
            )
            await pilot.press("d")
            await wait_until(lambda: _has(app, ConfirmDialog), 2.0)
            self.assertEqual(removed, ["db"])

    async def _open_delete_dialog(self, app, pilot, name="db"):
        table = await _ready(app, pilot)
        _move_to(app, table, name)
        await pilot.pause()
        await pilot.press("d")
        await wait_until(lambda: _has(app, ConfirmDialog), 2.0)

    async def test_the_confirm_dialog_opens_on_no_so_enter_cancels(self) -> None:
        app, svc = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await self._open_delete_dialog(app, pilot)
            focused = app.focused
            self.assertIsNotNone(focused)
            self.assertEqual(focused.id, BTN_CANCEL_ID)
            await pilot.press("enter")
            await wait_until(lambda: not _has(app, ConfirmDialog), 2.0)
            await pilot.pause(0.2)
            self.assertFalse(any(c[0] == "remove_container" for c in svc.calls))

    async def test_n_and_escape_cancel_the_confirm_dialog(self) -> None:
        for key in ("n", "escape"):
            app, svc = _app()
            async with app.run_test(size=(160, 40)) as pilot:
                await self._open_delete_dialog(app, pilot)
                await pilot.press(key)
                await wait_until(lambda: not _has(app, ConfirmDialog), 2.0)
                await pilot.pause(0.2)
                self.assertFalse(
                    any(c[0] == "remove_container" for c in svc.calls), key
                )

    async def test_y_confirms_with_force_pre_checked_for_a_running_container(
        self,
    ) -> None:
        app, svc = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await self._open_delete_dialog(app, pilot, "web")
            await pilot.press("y")
            await wait_until(
                lambda: ("remove_container", "web", True) in svc.calls, 3.0
            )

    async def test_space_on_the_force_toggle_clears_force(self) -> None:
        app, svc = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await self._open_delete_dialog(app, pilot, "web")
            await pilot.press("tab")  # No -> wraps to the Force toggle
            await pilot.pause()
            self.assertEqual(app.focused.id, CONFIRM_FORCE_CHECKBOX_ID)
            await pilot.press("space")
            await pilot.press("y")
            await wait_until(
                lambda: ("remove_container", "web", False) in svc.calls, 3.0
            )

    async def test_a_running_bulk_delete_refuses_a_second_delete(self) -> None:
        app, svc = _app()
        release = threading.Event()
        removed: list[str] = []

        def slow_remove(container_id: str, force: bool = False) -> CommandResult:
            removed.append(container_id)
            release.wait(2.0)
            return CommandResult.success()

        svc.remove_container = slow_remove  # type: ignore[method-assign]
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            _move_to(app, table, "db")
            await pilot.press("space", "d")
            await wait_until(lambda: _has(app, ConfirmDialog), 2.0)
            await pilot.press("y")
            await wait_until(lambda: removed == ["db"], 3.0)
            await pilot.press("d")
            await pilot.pause(0.2)
            self.assertFalse(_has(app, ConfirmDialog))
            release.set()
            await wait_until(
                lambda: any("Deleted" in n.message for n in app._notifications), 3.0
            )

    async def test_the_confirm_buttons_show_their_keys(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await self._open_delete_dialog(app, pilot)
            yes = app.screen.query_one(f"#{BTN_CONFIRM_ID}")
            no = app.screen.query_one(f"#{BTN_CANCEL_ID}")
            self.assertEqual(str(yes.label), "Delete [y]")
            self.assertEqual(str(no.label), "No [n]")

    async def test_space_marks_a_row_and_escape_clears_it(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            table.move_cursor(row=0)
            await pilot.press("space")
            await pilot.pause()
            self.assertTrue(app._tables.has_marks(TabID.CONTAINERS))
            await pilot.press("escape")
            await pilot.pause()
            self.assertFalse(app._tables.has_marks(TabID.CONTAINERS))


class ModalTests(unittest.IsolatedAsyncioTestCase):
    async def test_help_and_inspect_open_and_hand_focus_back(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            await pilot.press("question_mark")
            await wait_until(lambda: _has(app, HelpScreen), 2.0)
            await pilot.press("escape")
            await wait_until(lambda: not _has(app, HelpScreen), 2.0)

            _move_to(app, table, "web")
            await pilot.pause()
            await pilot.press("i")
            await wait_until(lambda: _has(app, InspectScreen), 3.0)
            await pilot.press("escape")
            await wait_until(lambda: not _has(app, InspectScreen), 2.0)
            await wait_until(lambda: table.has_focus, 2.0)

    async def test_the_whale_opens_on_tilde_and_closes_on_escape_or_tilde(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            for closer in ("escape", "tilde"):
                await pilot.press("tilde")
                await wait_until(lambda: _has(app, WhaleScreen), 2.0)
                await pilot.press(closer)
                await wait_until(lambda: not _has(app, WhaleScreen), 2.0)

    async def test_a_picker_modal_with_focus_opens_and_closes(self) -> None:
        """Focus moving inside a modal reaches the app's focus handler, which must
        not look for base-screen widgets on the modal (it once raised NoMatches)."""
        app, svc = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            await pilot.press("P")
            await wait_until(lambda: _has(app, PruneScreen), 2.0)
            await pilot.pause(0.2)
            await pilot.press("escape")
            await wait_until(lambda: not _has(app, PruneScreen), 2.0)
            await wait_until(lambda: table.has_focus, 2.0)
            self.assertFalse(any(c[0].startswith("prune_") for c in svc.calls))

    async def test_prune_screen_keys_stay_on_the_screen(self) -> None:
        """Keys the prune screen doesn't own must not reach the app's bindings
        (`s` would stop a container on the hidden tab), and its own keys tick."""
        app, svc = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            await pilot.press("P")
            await wait_until(lambda: _has(app, PruneScreen), 2.0)
            screen = app.screen_stack[-1]
            assert isinstance(screen, PruneScreen)
            await pilot.pause(0.2)
            await pilot.press("s", "x", "d")
            await pilot.pause(0.2)
            self.assertEqual(
                [
                    c
                    for c in svc.calls
                    if c[0] in ("stop_container", "restart_container")
                ],
                [],
            )
            self.assertEqual(screen.state.target_state("containers"), "all")
            await pilot.press("space")  # on the Stopped containers target: untick
            self.assertEqual(screen.state.target_state("containers"), "none")
            await pilot.press("S")  # all safe targets
            self.assertEqual(screen.state.target_state("containers"), "all")
            await pilot.press("down", "down", "space")  # Unused images
            self.assertEqual(screen.state.target_state("unused_images"), "all")

    async def test_prune_confirm_then_run_then_close(self) -> None:
        app, svc = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            await pilot.press("P")
            await wait_until(lambda: _has(app, PruneScreen), 2.0)
            await pilot.pause(0.2)
            await pilot.press("enter")  # asks first
            await pilot.pause(0.1)
            await pilot.press("n")
            await pilot.pause(0.1)
            self.assertFalse(any(c[0] == "remove_container" for c in svc.calls))
            await pilot.press("enter", "y")
            await wait_until(
                lambda: any(c[0] == "remove_container" for c in svc.calls), 3.0
            )
            screen = app.screen_stack[-1]
            await wait_until(lambda: screen.has_class("-done"), 3.0)
            await pilot.press("escape")
            await wait_until(lambda: not _has(app, PruneScreen), 2.0)

    async def test_prune_with_confirmation_off_runs_and_exits_cleanly(self) -> None:
        """With `confirm_prune` off, enter prunes at once, and the app can exit
        straight after: focus events then reach the handler in teardown, which
        once raised NoMatches / IndexError."""
        svc = MockDockerService(_snapshot)
        app = DockSurfApp(docker=svc, config=Config(confirm_prune=False))
        async with app.run_test(size=(80, 24)) as pilot:
            await _ready(app, pilot)
            await pilot.press("P")
            await wait_until(lambda: _has(app, PruneScreen), 2.0)
            await pilot.pause(0.2)
            await pilot.press("enter")
            await wait_until(
                lambda: any(c[0] == "remove_container" for c in svc.calls), 3.0
            )
            self.assertFalse(_has(app, ConfirmDialog))

    async def test_clicking_a_target_row_never_starts_a_prune(self) -> None:
        """A DataTable posts RowSelected when the highlighted row is clicked;
        with `confirm_prune` off that once ran the prune straight away."""
        svc = MockDockerService(_snapshot)
        app = DockSurfApp(docker=svc, config=Config(confirm_prune=False))
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            await pilot.press("P")
            await wait_until(lambda: _has(app, PruneScreen), 2.0)
            await pilot.pause(0.2)
            target_row = f"#{PRUNE_TARGETS_ID}"
            await pilot.click(target_row, offset=(4, 1))
            await pilot.click(target_row, offset=(4, 1))
            await pilot.pause(0.3)
            self.assertFalse(any(c[0] == "remove_container" for c in svc.calls))
            self.assertTrue(_has(app, PruneScreen))

    async def test_going_compact_keeps_the_focused_pane_visible(self) -> None:
        """Wide → tab to the preview → shrink: the preview must stay shown and
        focused, and esc flips back to the targets rather than doing nothing."""
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            await pilot.press("P")
            await wait_until(lambda: _has(app, PruneScreen), 2.0)
            screen = app.screen_stack[-1]
            assert isinstance(screen, PruneScreen)
            await pilot.pause(0.2)
            await pilot.press("tab")
            await pilot.resize_terminal(70, 20)
            await wait_until(lambda: screen.has_class("-compact"), 2.0)
            self.assertTrue(screen.has_class("-show-preview"))
            self.assertIs(screen.focused, screen.query_one(f"#{PRUNE_PREVIEW_ID}"))
            await pilot.press("escape")  # back to the targets, screen stays
            await pilot.pause(0.1)
            self.assertFalse(screen.has_class("-show-preview"))
            self.assertIs(screen.focused, screen.query_one(f"#{PRUNE_TARGETS_ID}"))
            self.assertTrue(_has(app, PruneScreen))

    async def test_data_arriving_during_confirm_waits_until_it_closes(self) -> None:
        """New candidates can arrive ticked; while the y/n prompt is up they
        must not change what `y` runs."""
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            await pilot.press("P")
            await wait_until(lambda: _has(app, PruneScreen), 2.0)
            screen = app.screen_stack[-1]
            assert isinstance(screen, PruneScreen)
            await pilot.pause(0.2)
            await pilot.press("enter")  # the y/n prompt
            await pilot.pause(0.1)
            before = screen.state.summary().counts
            snap = _snapshot()
            snap.containers.append(
                replace(
                    make_container("late", running=False),
                    state="exited",
                    status="Exited (0) 1 minute ago",
                )
            )
            screen.update_data(app._prune_candidates(snap, None), (), None)
            self.assertEqual(screen.state.summary().counts, before)
            await pilot.press("n")
            await pilot.pause(0.1)
            self.assertEqual(
                screen.state.summary().counts["containers"],
                before["containers"] + 1,
            )


class ImageReclaimTests(unittest.IsolatedAsyncioTestCase):
    """The marked-images footer and delete dialog quote what removal frees,
    from the df's per-image shared sizes, and the df is refetched after an
    image event without leaving the tab."""

    @staticmethod
    def _df(idle_shared: int) -> SystemDf:
        return SystemDf(
            entries=[DiskUsageEntry("Images", 2, 1, 800, 300)],
            total_size=800,
            total_reclaimable=300,
            image_shared_sizes={"sha256:web": 0, "sha256:idle": idle_shared},
        )

    async def test_footer_and_dialog_quote_the_unshared_size(self) -> None:
        app, svc = _app()
        svc.system_df = lambda: self._df(100)  # type: ignore[method-assign]
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            await pilot.press("2")
            await wait_until(lambda: app._details.image_shared_sizes() is not None, 3.0)
            table = app.query_one(f"#{TableID.IMAGES}", DataTable)
            table.focus()
            rows = app._tables.rows[TabID.IMAGES]
            table.move_cursor(row=next(i for i, r in enumerate(rows) if r.tag == "1"))
            await pilot.pause()
            await pilot.press("space")
            await pilot.pause()

            idle = next(r for r in rows if r.tag == "1")
            self.assertIn("frees 200.00B", app._images_footer([idle]))
            self.assertEqual(app._images_delete_note([idle]), " Frees 200.00B.")

            await pilot.press("escape")  # clear the mark: single-row dialog
            await pilot.press("d")
            await wait_until(lambda: _has(app, ConfirmDialog), 2.0)
            dialog = next(s for s in app.screen_stack if isinstance(s, ConfirmDialog))
            self.assertIn("Frees 200.00B.", dialog._message)

    async def test_only_image_and_volume_events_flag_the_df_stale(self) -> None:
        app, svc = _app()
        svc.system_df = lambda: self._df(100)  # type: ignore[method-assign]
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            await pilot.press("2")
            await wait_until(lambda: app._details.image_shared_sizes() is not None, 3.0)
            app._on_docker_event("container")
            self.assertIsNotNone(app._details.image_shared_sizes())
            app._on_docker_event("image")
            self.assertIsNone(app._details.image_shared_sizes())

    async def test_an_image_event_on_the_images_tab_refetches_the_df(self) -> None:
        app, svc = _app()
        reads: list[int] = []

        def df() -> SystemDf:
            reads.append(1)
            return self._df(100 if len(reads) == 1 else 50)

        svc.system_df = df  # type: ignore[method-assign]
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            await pilot.press("2")
            await wait_until(lambda: app._details.image_shared_sizes() is not None, 3.0)
            # Pretend the first reading is old enough that no retry delay applies.
            app._details.system_df_at -= 10
            app._on_docker_event("image")
            app.start_refresh()
            await wait_until(
                lambda: (
                    (app._details.image_shared_sizes() or {}).get("sha256:idle") == 50
                ),
                4.0,
            )
            self.assertEqual(len(reads), 2)


class DiskUsageScreenTests(unittest.IsolatedAsyncioTestCase):
    async def test_w_reports_a_failed_df_instead_of_showing_zeros(self) -> None:
        # MockDockerService stays connected and returns no entries, which is
        # what a timed out `df` looks like.
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            await pilot.press("w")
            await wait_until(
                lambda: any(n.severity == "error" for n in app._notifications), 3.0
            )
            await pilot.pause()
            self.assertFalse(_has(app, SystemDfScreen))


class ProgressScreenTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_rebuild_screen_is_laid_out_like_the_pull_screen(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            sizes = []
            for screen, view in (
                (PullProgressScreen("pull"), PULL_PROGRESS_VIEW_ID),
                (BuildProgressScreen("build"), BUILD_PROGRESS_VIEW_ID),
            ):
                await app.push_screen(screen)
                await pilot.pause()
                box = screen.query_one(Vertical)
                log = screen.query_one(f"#{view}")
                sizes.append((box.region, log.region))
                screen.dismiss()
                await pilot.pause()
            self.assertEqual(sizes[1], sizes[0])


class AutoRefreshTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_steady_event_stream_still_refreshes(self) -> None:
        fetches: list[int] = []

        def fetch() -> DockerSnapshot:
            fetches.append(1)
            return _snapshot()

        app = DockSurfApp(docker=MockDockerService(fetch))
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            before = len(fetches)
            for _ in range(30):  # one event every 0.1s, closer than the debounce
                app._on_docker_event("container")
                await pilot.pause(0.1)
            self.assertGreater(len(fetches), before)


class LogViewCapTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_view_is_capped_and_a_mouse_selection_follows_its_text(
        self,
    ) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            pane = app.query_one(f"#{LOG_PANE_ID}", LogPane)
            view = app.query_one(f"#{LOG_PANE_VIEW_ID}", SelectableRichLog)
            await wait_until(lambda: pane._container_id and not pane._following, 3.0)
            self.assertEqual(view.max_lines, LOG_BUFFER_MAXLEN)
            view.max_lines = 50  # the same trimming, without 20k writes
            pane.clear_log()
            pane._ingest_batch([LogLine(text=f"line-{i:03d}") for i in range(200)])
            await pilot.pause()
            self.assertEqual(len(view.lines), 50)
            self.assertEqual(view.lines[0].text.strip(), "line-150")

            await pilot.mouse_down(view, offset=(1, 3))
            await pilot.hover(view, offset=(9, 3))
            await pilot.mouse_up(view, offset=(9, 3))
            selected = app.screen.get_selected_text()
            self.assertIn("ine-", selected or "")

            pane._ingest_batch([LogLine(text=f"new-{i}") for i in range(5)])
            await pilot.pause()
            self.assertEqual(app.screen.get_selected_text(), selected)

            # Once the selected line itself is trimmed away, so is the selection.
            pane._ingest_batch([LogLine(text=f"more-{i}") for i in range(60)])
            await pilot.pause()
            self.assertFalse(app.screen.get_selected_text())

    async def test_a_drag_in_progress_stays_anchored_on_its_text(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            pane = app.query_one(f"#{LOG_PANE_ID}", LogPane)
            view = app.query_one(f"#{LOG_PANE_VIEW_ID}", SelectableRichLog)
            await wait_until(lambda: pane._container_id and not pane._following, 3.0)
            view.max_lines = 50
            pane.clear_log()
            pane._ingest_batch([LogLine(text=f"line-{i:03d}") for i in range(50)])
            await pilot.pause()

            await pilot.mouse_down(view, offset=(1, 3))
            await pilot.hover(view, offset=(9, 3))
            selected = app.screen.get_selected_text() or ""
            self.assertIn("ine-", selected)

            pane._ingest_batch([LogLine(text=f"new-{i}") for i in range(5)])
            await pilot.pause()
            self.assertEqual(app.screen.get_selected_text(), selected)
            # The next mouse move rebuilds the selection from the drag anchor.
            await pilot.hover(view, offset=(8, 3))
            extended = app.screen.get_selected_text() or ""
            self.assertEqual(extended.split("\n")[0], selected)
            await pilot.mouse_up(view, offset=(8, 3))


class LogMatchJumpTests(unittest.IsolatedAsyncioTestCase):
    async def test_n_lands_on_a_buffered_match_after_older_ones_are_evicted(
        self,
    ) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            pane = app.query_one(f"#{LOG_PANE_ID}", LogPane)
            view = app.query_one(f"#{LOG_PANE_VIEW_ID}", SelectableRichLog)
            await wait_until(lambda: pane._container_id and not pane._following, 3.0)
            pane._buffer = LogBuffer(maxlen=100)
            view.max_lines = 100
            pane.clear_log()
            pane._buffer.set_filter("hit")
            pane._ingest_batch([LogLine(text=f"hit-{i:02d}") for i in range(60)])
            pane._ingest_batch([LogLine(text="noise") for _ in range(80)])
            await pilot.pause()
            self.assertEqual(pane._buffer.match_count, 20)  # hit-40 .. hit-59

            view.focus()
            await pilot.press("n")  # the first buffered match
            await pilot.pause()
            top = view.lines[view.scroll_offset.y].text.strip()
            self.assertEqual(top, "hit-40")

    async def test_n_skips_wrapped_matches_the_view_has_trimmed(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            pane = app.query_one(f"#{LOG_PANE_ID}", LogPane)
            view = app.query_one(f"#{LOG_PANE_VIEW_ID}", SelectableRichLog)
            await wait_until(lambda: pane._container_id and not pane._following, 3.0)
            view.max_lines = 50
            pane.clear_log()
            pane.toggle_wrap()
            pane._buffer.set_filter("hit")
            lines = [LogLine(text=f"hit-{i:02d} " + "word " * 60) for i in range(40)]
            pane._ingest_batch(lines)
            await pilot.pause()
            self.assertEqual(pane._buffer.match_count, len(view.line_starts))
            self.assertLess(pane._buffer.match_count, 40)

            def top() -> str:
                return view.lines[view.scroll_offset.y].text.split()[0]

            view.focus()
            await pilot.press("n")
            await pilot.pause()
            first = top()
            await pilot.press("n")
            await pilot.pause()
            self.assertNotEqual(top(), first)

    async def test_n_lands_on_each_match_when_matches_wrap(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            await _ready(app, pilot)
            pane = app.query_one(f"#{LOG_PANE_ID}", LogPane)
            view = app.query_one(f"#{LOG_PANE_VIEW_ID}", SelectableRichLog)
            await wait_until(lambda: pane._container_id and not pane._following, 3.0)
            pane.clear_log()
            pane.toggle_wrap()
            pane._buffer.set_filter("hit")
            lines = [LogLine(text=f"hit-{i:02d} " + "word " * 60) for i in range(40)]
            pane._ingest_batch(lines)
            await pilot.pause()
            self.assertGreater(len(view.lines), 80)  # the matches do wrap

            def top() -> str:
                return view.lines[view.scroll_offset.y].text.split()[0]

            view.focus()
            for expected in ("hit-00", "hit-01", "hit-02"):
                await pilot.press("n")
                await pilot.pause()
                self.assertEqual(top(), expected)

            # Trimming the view moves the later matches up.
            view.max_lines = len(view.lines)
            pane._ingest_batch([LogLine(text="hit-40 " + "word " * 60)])
            await pilot.press("n")
            await pilot.pause()
            self.assertEqual(top(), "hit-03")

            # So does re-rendering.
            pane.toggle_timestamps()
            await pilot.press("n")
            await pilot.pause()
            self.assertEqual(top(), "hit-04")


class ResizeTests(unittest.IsolatedAsyncioTestCase):
    async def test_resize_keeps_the_cursor_row_and_marks(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            _move_to(app, table, "solo")
            await pilot.press("space")
            await pilot.pause()
            key = app._focused_row_key(TabID.CONTAINERS)
            marked = set(app._tables.marked[TabID.CONTAINERS])
            self.assertEqual(len(marked), 1)
            for size, mode in (((80, 24), "compact"), ((160, 40), "wide")):
                await pilot.resize_terminal(*size)
                await wait_until(lambda: app._view.layout.value == mode, 3.0)
                await pilot.pause()
                self.assertEqual(app._focused_row_key(TabID.CONTAINERS), key)
                self.assertEqual(set(app._tables.marked[TabID.CONTAINERS]), marked)

    async def test_streams_follow_the_layout(self) -> None:
        app, svc = _app()
        async with app.run_test(size=(160, 40)) as pilot:
            table = await _ready(app, pilot)
            _move_to(app, table, "web")
            await wait_until(lambda: app._live.stats_target == "web", 3.0)
            await pilot.resize_terminal(80, 24)
            await wait_until(lambda: app._live.stats_target is None, 3.0)
            await wait_until(lambda: app._live.log_target is None, 3.0)
            svc.calls.clear()
            await pilot.press("down", "up")
            await pilot.pause(0.6)
            self.assertFalse(
                any(c[0] in ("stream_stats", "stream_logs") for c in svc.calls)
            )

    async def test_z_overlay_round_trip_in_compact(self) -> None:
        app, _ = _app()
        async with app.run_test(size=(80, 24)) as pilot:
            table = await _ready(app, pilot)
            _move_to(app, table, "web")
            await pilot.press("z")
            await wait_until(lambda: app.query_one(f"#{SIDE_COLUMN_ID}").display, 2.0)
            self.assertFalse(app.query_one(f"#{LIST_PANEL_ID}").display)
            await pilot.press("escape")
            await wait_until(lambda: app.query_one(f"#{LIST_PANEL_ID}").display, 2.0)
            self.assertFalse(app.query_one(f"#{SIDE_COLUMN_ID}").display)
            await wait_until(lambda: table.has_focus, 2.0)


class ReconnectTests(unittest.IsolatedAsyncioTestCase):
    async def test_offline_state_shows_and_recovers_after_a_daemon_drop(self) -> None:
        svc = MockDockerService(lambda: EMPTY_SNAPSHOT)
        streams = {"n": 0}

        def stream_events():
            streams["n"] += 1
            if streams["n"] == 1:
                return FakeEventStream(error=ConnectionError("daemon down"))
            return FakeEventStream()

        def ensure_connected() -> ConnectionState:
            svc._connected = True
            svc.connection = _CONNECTED_STATE
            return svc.connection

        svc.stream_events = stream_events  # type: ignore[method-assign]
        svc.ensure_connected = ensure_connected  # type: ignore[method-assign]
        app = DockSurfApp(docker=svc)
        async with app.run_test(size=(160, 40)) as pilot:
            await pilot.pause()
            # Generous timeouts: the retry backs off ~2 s and the full suite is busy.
            await wait_until(lambda: app._view.connection == "offline", 8.0)
            self.assertIn("offline", str(app.query_one(f"#{TOP_BAR_ID}").content))
            await wait_until(lambda: app._view.connection == "live", 10.0)
            self.assertEqual(app._view.connection_message, "")


if __name__ == "__main__":
    unittest.main()
