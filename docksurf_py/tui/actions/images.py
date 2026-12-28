"""ImageActionHandler — pull, tag, layer history, mark-all-dangling."""

import logging

from rich.markup import escape
from rich.table import Table
from textual import work
from textual.widgets import DataTable, TabbedContent

from docksurf_py.core.docker import format_size, split_image_ref
from docksurf_py.core.models import CommandResult, Image, ImageLayer, ImagePlatform
from docksurf_py.core.render.images import layers_summary, layers_title
from docksurf_py.core.render.palette import fg
from docksurf_py.core.state.tables import row_key
from docksurf_py.core.types import TabID
from docksurf_py.tui.actions.common import _Base, _display_name
from docksurf_py.tui.ids import DETAIL_PANE_ID, LAYERS_PANEL_ID
from docksurf_py.tui.widgets import (
    DetailPane,
    LayerHistoryScreen,
    LayersPanel,
    PromptField,
    PromptScreen,
    PullProgressScreen,
)

logger = logging.getLogger(__name__)


def _format_pull_chunk(chunk: dict) -> str | None:
    """Format one `docker pull` progress dict into a display line, or None.

    Layer-scoped chunks (`id` present) are prefixed with the short layer id;
    top-level status lines (Pulling from…, Digest…, Status…) are bolded.
    """
    status = chunk.get("status")
    if not status:
        return None
    layer = chunk.get("id")
    if layer:
        return f"[cyan]{escape(str(layer))}[/]  {escape(str(status))}"
    return f"[b]{escape(str(status))}[/]"


def _join_ref(repository: str, tag: str) -> str:
    """`repo:tag`, or `repo@sha256:…` when `tag` is a digest."""
    return f"{repository}{'@' if ':' in tag else ':'}{tag}"


def _render_layers(layers: list[ImageLayer]) -> Table:
    """Build the `docker history` layer table for `LayerHistoryScreen`."""
    table = Table(box=None, expand=True)
    table.add_column("Size", justify="right", style="cyan", width=12)
    table.add_column("Created by")
    for layer in layers:
        command = layer.created_by or "—"
        # docker history prefixes real build steps with "/bin/sh -c #(nop) " for
        # metadata ops and "/bin/sh -c " for RUN — trim the noise for readability.
        command = command.replace("/bin/sh -c #(nop) ", "").replace(
            "/bin/sh -c ", "RUN "
        )
        table.add_row(format_size(layer.size_bytes), command)
    return table


class ImageActionHandler(_Base):
    """Image-tab actions: pull (with live progress), layer history, tag, and a
    one-key mark-all-dangling convenience that feeds the existing bulk delete.

    Each action guards the Images tab and notifies a hint elsewhere, mirroring
    how container actions guard on a focused container.
    """

    _IMAGE_TAB_HINT = "Switch to the Images tab and select an image"

    def _on_images_tab(self) -> bool:
        return self.query_one(TabbedContent).active == TabID.IMAGES

    def _get_focused_image(self) -> Image | None:
        item = self._get_focused_resource(TabID.IMAGES)
        return item if isinstance(item, Image) else None

    def _sync_image_platform(self) -> None:
        """Lazily fetch and cache the focused image's Architecture and Os.

        `get_images()` (`docker/fetcher.py`) no longer inspects every image
        eagerly. They are detail-card only, so it's fetched once per
        image id here instead. Idempotent like
        `LiveStatsController._sync_stats`: no-ops once cached, and dedupes
        against a fetch already in flight for the same image.
        """
        image = self._get_focused_image()
        target = image.id if image is not None else None

        if not self._details.want_platform(target):
            return
        assert target is not None
        self._fetch_image_platform(target)

    @work(thread=True)
    def _fetch_image_platform(self, image_id: str) -> None:
        platform = self.docker.image_platform(image_id)
        self.call_from_thread(self._apply_image_platform, image_id, platform)

    def _apply_image_platform(
        self, image_id: str, platform: ImagePlatform | None
    ) -> None:
        self._details.store_platform(image_id, platform)
        if not self._on_images_tab():
            return
        entry = self._resource_registry[TabID.IMAGES]
        table = self.query_one(f"#{entry.table_id}", DataTable)
        row = table.cursor_row
        if row is None:
            return
        pane = self.query_one(f"#{DETAIL_PANE_ID}", DetailPane)
        try:
            entry.show_details(pane, row)
        except IndexError:
            pass

    def _sync_image_layers(self) -> None:
        """Show the focused image's layers and fetch them if they aren't cached.

        Called from the debounced side retarget, so holding `↓` over many
        images fetches only the one the cursor settles on. A history never
        changes for an image id, so it is fetched once.
        """
        if not self._on_images_tab():
            return
        image = self._get_focused_image()
        self._paint_image_layers(image)
        if image is not None and self._details.want_layers(image.id):
            self._fetch_image_layers(image.id)

    @work(thread=True)
    def _fetch_image_layers(self, image_id: str) -> None:
        layers = self.docker.image_history(image_id)
        self.call_from_thread(self._apply_image_layers, image_id, layers)

    def _apply_image_layers(
        self, image_id: str, layers: list[ImageLayer] | None
    ) -> None:
        self._details.store_layers(image_id, layers)
        if not self.is_running or not self._on_images_tab():
            return
        image = self._get_focused_image()
        if image is not None and image.id == image_id:
            self._paint_image_layers(image)

    def _paint_image_layers(self, image: Image | None) -> None:
        """Paint the layers panel from the cache (or a placeholder)."""
        panel = self.query_one(f"#{LAYERS_PANEL_ID}", LayersPanel)
        p = self._view.palette
        if image is None:
            panel.show_message("layers", fg(p, "muted", "select an image"))
            return
        layers = self._details.layers(image.id)
        if layers is not None:
            panel.show_layers(
                layers_title(layers),
                lambda width, height: layers_summary(layers, p, height, width),
            )
        elif image.id in self._details.layers_unavailable:
            panel.show_message("layers", fg(p, "muted", "history unavailable"))
        else:
            panel.show_message("layers · …", fg(p, "muted", "loading layers…"))

    def _handle_write_result(self, result: CommandResult) -> None:
        """Shared success/failure handling for the simple create/tag/connect
        writes (also used by Volume/Network handlers via the composed app)."""
        if result.ok:
            logger.info("%s", result.message)
            self.notify(result.message)
            self.start_refresh()
        else:
            logger.warning("Action failed: %s", result.message)
            self.notify(f"Error: {result.message}", severity="error")

    @work
    async def action_pull_image(self) -> None:
        if not self._on_images_tab():
            self.notify(self._IMAGE_TAB_HINT, severity="warning")
            return
        values = await self.push_screen_wait(
            PromptScreen(
                "Pull image",
                [PromptField("Image (name:tag)", placeholder="e.g. alpine:latest")],
            )
        )
        if values is None:
            return
        ref = values[0].strip()
        if not ref:
            self.notify("No image specified", severity="warning")
            return
        repository, tag = split_image_ref(ref)
        screen = PullProgressScreen(f"Pulling {_join_ref(repository, tag)}")
        self.push_screen(screen)
        self._execute_pull(screen, repository, tag)

    # TODO: Refactor to reduce complexity.
    @work(thread=True)
    def _execute_pull(
        self, screen: PullProgressScreen, repository: str, tag: str
    ) -> None:
        stream = self.docker.stream_pull(repository, tag)
        error: str | None = None
        aborted = False
        last: dict[str, str] = {}
        for chunk in stream:
            if not isinstance(chunk, dict):
                continue
            if chunk.get("error"):
                error = str(chunk["error"])
                line: str | None = f"[red]{escape(error)}[/]"
            else:
                layer = str(chunk.get("id") or "")
                status = str(chunk.get("status") or "")
                if not status or last.get(layer) == status:
                    continue
                last[layer] = status
                line = _format_pull_chunk(chunk)
            if not line:
                continue
            try:
                self.call_from_thread(screen.append, line)
            except Exception:
                aborted = True
                break
        try:
            self.call_from_thread(
                self._finish_pull, screen, repository, tag, error, aborted
            )
        except Exception:
            pass

    def _finish_pull(
        self,
        screen: PullProgressScreen,
        repository: str,
        tag: str,
        error: str | None,
        aborted: bool = False,
    ) -> None:
        ref = _join_ref(repository, tag)
        if aborted:
            logger.warning(
                "Pull progress display for %s lost mid-stream — outcome unknown",
                ref,
            )
            self.notify(
                f"Lost the progress display for {ref} — check "
                "`docker images` for the result",
                severity="warning",
            )
            return
        if error:
            self.notify(f"Pull failed: {error}", severity="error")
        else:
            msg = f"Pulled {ref}"
            logger.info("%s", msg)
            screen.append("[green]✓ Pull complete[/]")
            self.notify(msg)
            self.start_refresh()

    @work
    async def action_tag_image(self) -> None:
        if not self._on_images_tab():
            self.notify(self._IMAGE_TAB_HINT, severity="warning")
            return
        image = self._get_focused_image()
        if image is None:
            self.notify(self._IMAGE_TAB_HINT, severity="warning")
            return
        values = await self.push_screen_wait(
            PromptScreen(
                f"Tag {escape(image.repository)}:{escape(image.tag)}",
                [
                    PromptField("Repository", value=image.repository),
                    PromptField("Tag", value="latest"),
                ],
            )
        )
        if values is None:
            return
        repository, tag = (v.strip() for v in values)
        if not repository:
            self.notify("Repository is required", severity="warning")
            return
        self._execute_tag(image.id, repository, tag or "latest")

    @work(thread=True)
    def _execute_tag(self, image_id: str, repository: str, tag: str) -> None:
        result = self.docker.tag_image(image_id, repository, tag)
        self.call_from_thread(self._handle_write_result, result)

    def action_image_history(self) -> None:
        if not self._on_images_tab():
            self.notify(self._IMAGE_TAB_HINT, severity="warning")
            return
        image = self._get_focused_image()
        if image is None:
            self.notify(self._IMAGE_TAB_HINT, severity="warning")
            return
        self._execute_history(image.id, _display_name(image))

    @work(thread=True)
    def _execute_history(self, image_id: str, name: str) -> None:
        layers = self.docker.image_history(image_id)
        if layers is None:
            self.call_from_thread(
                self.notify,
                f"Could not load history for {escape(name)}",
                severity="error",
            )
            return
        table = _render_layers(layers)
        self.call_from_thread(
            self.push_screen, LayerHistoryScreen(f"History — {name}", table)
        )

    def action_mark_all_dangling(self) -> None:
        if not self._on_images_tab():
            self.notify(self._IMAGE_TAB_HINT, severity="warning")
            return
        if not self.snapshot:
            return
        dangling = [i for i in self.snapshot.images if i.is_dangling]
        if not dangling:
            self.notify("No dangling images")
            return
        keys = [key for img in dangling if (key := row_key(img)) is not None]
        self._tables.mark(TabID.IMAGES, keys)
        self._rerender_active_table()
        self.notify(f"Marked {len(dangling)} dangling image(s) — press d to remove")
