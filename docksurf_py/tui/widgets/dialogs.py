"""ConfirmDialog, PromptField, PromptScreen — generic confirm/prompt modals."""

from dataclasses import dataclass

from rich.markup import escape
from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.reactive import reactive
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Static

from docksurf_py.tui.ids import (
    BTN_CANCEL_ID,
    BTN_CONFIRM_ID,
    BTN_PROMPT_CANCEL_ID,
    BTN_PROMPT_OK_ID,
    CONFIRM_FORCE_CHECKBOX_ID,
)


class ForceToggle(Static, can_focus=True):
    """A one-line `[x] label` toggle (space or a click flips it).

    Replaces Textual's `Checkbox` here: that one is a bordered, full-width
    bar that reads like a text field and colours its tick green — the wrong
    signal on a destructive option. This one is plain text, muted when off
    and warning-coloured when on (see `ConfirmDialog ForceToggle` in
    `app.tcss`).
    """

    BINDINGS = [Binding("space", "flip", "Toggle", show=False)]

    value: reactive[bool] = reactive(False, toggle_class="-on")

    def __init__(self, label: str, value: bool = False, *, id: str | None = None):
        super().__init__(id=id)
        self._label = label
        self.value = value

    def render(self) -> Text:
        return Text(f"{'[x]' if self.value else '[ ]'} {self._label}")

    def action_flip(self) -> None:
        self.value = not self.value

    def on_click(self) -> None:
        self.action_flip()


class ConfirmDialog(ModalScreen):
    """A modal confirmation dialog.

    Dismisses with a plain `bool` when `force_default` is left `None` — the
    behavior every existing caller (Compose down, bulk-delete preview,
    prune, etc.) still gets. Passing a `bool` for `force_default` adds a
    "Force" checkbox (pre-checked to that default) and the dialog instead
    dismisses with `(confirmed, force)`.

    Keys: `y` confirms; `n` and `Esc` cancel. "No" holds focus on open, so a
    stray Enter or Space cancels — the destructive button is never the
    default. `verb` names what `y` will do ("Delete", "Compose down", …) and
    doubles as the box's title; `destructive=False` drops the red styling for
    actions that remove nothing (a rebuild).
    """

    BINDINGS = [
        Binding("y", "confirm", "Yes", show=False),
        Binding("n", "cancel", "No", show=False),
        Binding("escape", "cancel", "No", show=False),
    ]

    def __init__(
        self,
        message: str,
        force_default: bool | None = None,
        *,
        verb: str | None = None,
        force_label: str = "Force",
        destructive: bool = True,
    ) -> None:
        super().__init__()
        self._message = message
        self._force_default = force_default
        self._verb = verb
        self._force_label = force_label
        self._destructive = destructive

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(self._message)
            if self._force_default is not None:
                yield ForceToggle(
                    self._force_label,
                    self._force_default,
                    id=CONFIRM_FORCE_CHECKBOX_ID,
                )
            with Horizontal():
                yield Button(
                    f"{self._verb or 'Yes'} \\[y]",
                    variant="error" if self._destructive else "primary",
                    id=BTN_CONFIRM_ID,
                )
                yield Button("No \\[n]", variant="default", id=BTN_CANCEL_ID)

    def on_mount(self) -> None:
        box = self.query_one(Vertical)
        if self._verb:
            box.border_title = self._verb
        box.set_class(self._destructive, "-destructive")
        self.query_one(f"#{BTN_CANCEL_ID}", Button).focus()

    def _result(self, confirmed: bool) -> bool | tuple[bool, bool]:
        if self._force_default is None:
            return confirmed
        force = self.query_one(f"#{CONFIRM_FORCE_CHECKBOX_ID}", ForceToggle).value
        return (confirmed, force)

    def action_confirm(self) -> None:
        self.dismiss(self._result(True))

    def action_cancel(self) -> None:
        self.dismiss(self._result(False))

    @on(Button.Pressed, f"#{BTN_CONFIRM_ID}")
    def _confirm(self) -> None:
        self.action_confirm()

    @on(Button.Pressed, f"#{BTN_CANCEL_ID}")
    def _cancel(self) -> None:
        self.action_cancel()


@dataclass(frozen=True)
class PromptField:
    """One labeled text input in a `PromptScreen`."""

    label: str
    value: str = ""
    placeholder: str = ""


class PromptScreen(ModalScreen):
    """A small multi-field text-input modal.

    One `Label` + `Input` per field, pre-filled from `PromptField.value`.
    Enter on any field but the last moves focus to the next one; Enter on the
    last field (or the OK button) dismisses with `[input.value, ...]` in
    field order. Escape or Cancel dismisses with `None`.
    """

    def __init__(self, title: str, fields: list[PromptField]) -> None:
        super().__init__()
        self._title = title
        self._fields = fields
        self._inputs: list[Input] = []

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(f"[b]{escape(self._title)}[/b]", id="prompt-title")
            for i, field in enumerate(self._fields):
                yield Label(field.label)
                yield Input(
                    value=field.value,
                    placeholder=field.placeholder,
                    id=f"prompt-input-{i}",
                )
            with Horizontal():
                yield Button("OK", variant="primary", id=BTN_PROMPT_OK_ID)
                yield Button("Cancel", variant="default", id=BTN_PROMPT_CANCEL_ID)

    def on_mount(self) -> None:
        self._inputs = list(self.query(Input))
        if self._inputs:
            self._inputs[0].focus()

    def _submit(self) -> None:
        self.dismiss([i.value for i in self._inputs])

    @on(Input.Submitted)
    def _on_input_submitted(self, event: Input.Submitted) -> None:
        if not self._inputs:
            return
        if event.input is self._inputs[-1]:
            self._submit()
        else:
            idx = self._inputs.index(event.input)
            self._inputs[idx + 1].focus()

    @on(Button.Pressed, f"#{BTN_PROMPT_OK_ID}")
    def _on_ok(self) -> None:
        self._submit()

    @on(Button.Pressed, f"#{BTN_PROMPT_CANCEL_ID}")
    def _on_cancel(self) -> None:
        self.dismiss(None)

    def on_key(self, event) -> None:
        if event.key == "escape":
            event.stop()
            self.dismiss(None)
