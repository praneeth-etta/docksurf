"""InspectHandler — the `docker inspect` escape hatch for any resource."""

import json

from rich.markup import escape
from textual import work
from textual.widgets import TabbedContent

from docksurf_py.core.models import ComposeProject, Image
from docksurf_py.core.state.tables import RowGroup, row_key
from docksurf_py.tui.actions.common import _display_name
from docksurf_py.tui.base import MixinBase
from docksurf_py.tui.widgets import InspectScreen


class InspectHandler(MixinBase):
    """The `docker inspect` escape hatch — full raw JSON for any resource on
    any tab, in a scrollable/searchable modal (see `InspectScreen`)."""

    def action_inspect(self) -> None:
        active = self.query_one(TabbedContent).active
        item = self._get_focused_resource(active)
        if item is None:
            self.notify("Nothing selected to inspect", severity="warning")
            return
        if isinstance(item, ComposeProject):
            self.notify(
                "Select a container within the project to inspect",
                severity="warning",
            )
            return
        if isinstance(item, RowGroup):
            self.notify(
                "Select an item within the group to inspect", severity="warning"
            )
            return
        key = row_key(item)
        if key is None:
            self.notify("Nothing selected to inspect", severity="warning")
            return
        kind, ref = key
        if isinstance(item, Image):
            # An image's row key carries `id|repo:tag` for per-tag identity
            ref = item.id
        self._execute_inspect(kind, ref, _display_name(item))

    @work(thread=True)
    def _execute_inspect(self, kind: str, ref: str, name: str) -> None:
        attrs = self.docker.inspect_resource(kind, ref)
        if attrs is None:
            self.call_from_thread(
                self.notify,
                f"Could not inspect {kind} {escape(name)}",
                severity="error",
            )
            return
        text = json.dumps(attrs, indent=2, default=str)
        self.call_from_thread(
            self.push_screen, InspectScreen(f"Inspect — {kind}: {name}", text)
        )
