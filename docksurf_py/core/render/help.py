"""The `?` help screen's content: which scope and section each binding belongs
to, how key pairs merge, which keys are destructive, how the sections order for
the active tab, filter, split over columns, and the markup. Pure: the tui
reflects `BINDINGS` into rows and paints what this returns.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import NamedTuple

from rich.markup import escape

from docksurf_py.core.render.palette import Palette, blend, fg, key_chip, pill
from docksurf_py.core.types import SafeMarkup, TabID

GLOBAL = "Global"
CONTAINERS = "Containers tab"
COMPOSE = "Compose project"
LOGS = "Containers tab (logs panel)"
IMAGES = "Images tab"
VOLUMES = "Volumes tab"
NETWORKS = "Networks tab"
JUMP = "Images, Volumes, Networks tabs"
PRUNE = "Prune screen"

# Keys that drive the logs panel. They are implemented by the container action
# handler, so reflection can't tell them from the rest of its actions; a test
# checks every name here still exists there.
LOG_PANEL_ACTIONS: frozenset[str] = frozenset(
    {
        "follow_logs",
        "clear_logs",
        "log_options",
        "toggle_timestamps",
        "toggle_log_wrap",
        "next_match",
        "prev_match",
        "log_top",
        "log_bottom",
        "export_logs",
    }
)

# Actions that delete or destroy something: their chip is drawn in the error
# colour ("asks first").
DESTRUCTIVE_ACTIONS: frozenset[str] = frozenset(
    {"delete", "kill_container", "compose_down", "prune"}
)

# --- Sections ----------------------------------------------------------------

S_CONTAINERS = "containers"
S_PROJECT = "project"
S_NAVIGATE = "navigate"
S_ACTIONS = "actions"
S_LOGS = "logs"
S_IMAGES = "images"
S_VOLUMES = "volumes"
S_NETWORKS = "networks"
S_APP = "app"
S_PRUNE = "prune"
S_OTHER = "other"

SECTION_TITLES: dict[str, str] = {
    S_CONTAINERS: "CONTAINERS",
    S_PROJECT: "ON A PROJECT ROW",
    S_NAVIGATE: "NAVIGATE",
    S_ACTIONS: "ACTIONS",
    S_LOGS: "LOGS",
    S_IMAGES: "IMAGES",
    S_VOLUMES: "VOLUMES",
    S_NETWORKS: "NETWORKS",
    S_APP: "APP",
    S_PRUNE: "PRUNE",
    S_OTHER: "OTHER TABS",
}

# The section that holds a tab's own keys.
TAB_SECTIONS: dict[TabID, str] = {
    TabID.CONTAINERS: S_CONTAINERS,
    TabID.IMAGES: S_IMAGES,
    TabID.VOLUMES: S_VOLUMES,
    TabID.NETWORKS: S_NETWORKS,
}

# How a section is named after a key in the "other tabs" list (`· images`).
_OTHER_HINTS: dict[str, str] = {
    S_CONTAINERS: "containers",
    S_PROJECT: "project row",
    S_IMAGES: "images",
    S_VOLUMES: "volumes",
    S_NETWORKS: "networks",
}
_OTHER_ORDER = (S_CONTAINERS, S_PROJECT, S_IMAGES, S_VOLUMES, S_NETWORKS)

# Where a Global action's key goes; an unlisted one lands in ACTIONS.
ACTION_SECTIONS: dict[str, str] = {
    "switch_tab_1": S_NAVIGATE,
    "switch_tab_2": S_NAVIGATE,
    "switch_tab_3": S_NAVIGATE,
    "switch_tab_4": S_NAVIGATE,
    "prev_tab": S_NAVIGATE,
    "next_tab": S_NAVIGATE,
    "open_search": S_NAVIGATE,
    "toggle_mark": S_NAVIGATE,
    "clear_marks": S_NAVIGATE,
    "cycle_chip": S_NAVIGATE,
    "toggle_side": S_NAVIGATE,
    "inspect": S_ACTIONS,
    "delete": S_ACTIONS,
    "new_resource": S_ACTIONS,
    "yank": S_ACTIONS,
    "prune": S_ACTIONS,
    "system_df": S_ACTIONS,
    "refresh": S_ACTIONS,
    "container_top": S_CONTAINERS,
    "switch_context": S_APP,
    "cycle_theme": S_APP,
    "show_whale": S_APP,
    "help": S_APP,
    "quit": S_APP,
}


class HelpRow(NamedTuple):
    key: str  # a Textual key name (`plus`, `ctrl+u`) or an already-friendly label
    description: str
    scope: str
    action: str = ""
    # A section that overrides the one derived from scope and action.
    section: str = ""
    # More keys shown after `key` as their own chips (a merged pair: `n` `N`).
    extra_keys: tuple[str, ...] = ()


# Real shortcuts that never go through BINDINGS (the table and the log pane
# handle them directly), so they can't be reflected.
EXTRA_ROWS: tuple[HelpRow, ...] = (
    HelpRow("Tab", "Switch panel", GLOBAL, section=S_NAVIGATE),
    HelpRow("↑ / ↓", "Move between rows", GLOBAL, section=S_NAVIGATE),
    HelpRow("enter", "Jump to the related container", JUMP, section=S_NAVIGATE),
    HelpRow("/", "Filter logs (esc clears)", LOGS),
    HelpRow("ctrl+p", "Command palette", GLOBAL, section=S_APP),
)

# The Prune screen's own keys, shown first when `?` is pressed there.
PRUNE_ROWS: tuple[HelpRow, ...] = (
    HelpRow("space", "Tick the target or item under the cursor", PRUNE),
    HelpRow("a", "Tick everything in the focused target", PRUNE),
    HelpRow("S", "Tick every safe target", PRUNE),
    HelpRow("A", "Cycle the age filter", PRUNE),
    HelpRow("i", "Inspect the focused item", PRUNE),
    HelpRow("enter", "Prune what is ticked", PRUNE),
    HelpRow("tab", "Switch between targets and preview", PRUNE),
    HelpRow("esc", "Back", PRUNE),
)

# Key pairs the sheet shows as one row: (actions, first key label, more keys,
# description). Only merged when every action is present.
MERGES: tuple[tuple[tuple[str, ...], str, tuple[str, ...], str], ...] = (
    (
        ("switch_tab_1", "switch_tab_2", "switch_tab_3", "switch_tab_4"),
        "1–4",
        (),
        "Jump to tab",
    ),
    (("prev_tab", "next_tab"), "[", ("]",), "Previous / next tab"),
    (("next_match", "prev_match"), "n", ("N",), "Next / previous match"),
    (("log_top", "log_bottom"), "g", ("G",), "Top / bottom of the logs"),
    (
        ("network_connect", "network_disconnect"),
        "v",
        ("m",),
        "Connect / disconnect",
    ),
)

_KEY_NAMES = {
    "plus": "+",
    "minus": "-",
    "question_mark": "?",
    "slash": "/",
    "escape": "esc",
    "enter": "⏎",
    "space": "space",
    "tilde": "~",
}


def display_key(key: str) -> str:
    """`plus` -> `+`, `ctrl+u` -> `^u`, `escape` -> `esc`; anything else as is."""
    if key in _KEY_NAMES:
        return _KEY_NAMES[key]
    if key.startswith("ctrl+"):
        return "^" + key.removeprefix("ctrl+")
    return key


def scope_for(
    action: str,
    container_actions: frozenset[str],
    project_actions: frozenset[str],
    tab_actions: Mapping[str, frozenset[str]],
) -> str:
    """The scope a bound action belongs to: Compose project, logs panel,
    Containers tab, one of the per-tab handlers, or Global."""
    if action in project_actions:
        return COMPOSE
    if action in LOG_PANEL_ACTIONS and action in container_actions:
        return LOGS
    if action in container_actions:
        return CONTAINERS
    for label, actions in tab_actions.items():
        if action in actions:
            return label
    return GLOBAL


def row_section(row: HelpRow) -> str:
    """The section a row is listed under."""
    if row.section:
        return row.section
    by_scope = {
        COMPOSE: S_PROJECT,
        CONTAINERS: S_CONTAINERS,
        LOGS: S_LOGS,
        IMAGES: S_IMAGES,
        VOLUMES: S_VOLUMES,
        NETWORKS: S_NETWORKS,
        JUMP: S_NAVIGATE,
        PRUNE: S_PRUNE,
    }
    if row.scope in by_scope:
        return by_scope[row.scope]
    return ACTION_SECTIONS.get(row.action, S_ACTIONS)


def is_destructive(row: HelpRow) -> bool:
    return row.action in DESTRUCTIVE_ACTIONS


def row_keys(row: HelpRow) -> tuple[str, ...]:
    """Every key label of a row, in order."""
    return (display_key(row.key), *(display_key(k) for k in row.extra_keys))


def apply_merges(rows: Iterable[HelpRow]) -> list[HelpRow]:
    """Drop exact duplicates and collapse each `MERGES` group into one row (at
    the position of its first member)."""
    unique: list[HelpRow] = []
    for row in rows:
        if row not in unique:
            unique.append(row)
    present = {r.action for r in unique if r.action}
    out: list[HelpRow] = []
    consumed: set[str] = set()
    for row in unique:
        merge = next(
            (m for m in MERGES if row.action in m[0] and set(m[0]) <= present), None
        )
        if merge is None:
            out.append(row)
            continue
        actions, key, more, description = merge
        if actions[0] in consumed:
            continue
        consumed.add(actions[0])
        out.append(row._replace(key=key, extra_keys=more, description=description))
    return out


# --- Layout ------------------------------------------------------------------


@dataclass(frozen=True)
class HelpSection:
    """One block of the sheet: a heading, an optional badge (`this tab`) and its
    rows, each with an optional muted hint after the description."""

    title: str
    rows: tuple[HelpRow, ...]
    badge: str = ""
    hints: tuple[str, ...] = ()

    @property
    def height(self) -> int:
        """Lines it takes: heading, rule, the rows, a blank line after."""
        return len(self.rows) + 3


def _matches(row: HelpRow, section: str, query: str) -> bool:
    haystack = " ".join(
        [*row_keys(row), row.description, SECTION_TITLES.get(section, "")]
    ).lower()
    return all(word in haystack for word in query.lower().split())


def layout_sections(
    rows: Iterable[HelpRow],
    active: TabID | None,
    query: str = "",
    first: str = "",
) -> list[HelpSection]:
    """The sheet's sections in display order: the active tab's keys (or the
    `first` section's, for the Prune screen) with a badge, then navigate,
    actions and logs, the keys of the other tabs together, and the app keys.
    `query` keeps only the rows whose key, description or section matches every
    word. Empty sections are dropped."""
    by_section: dict[str, list[HelpRow]] = defaultdict(list)
    for row in apply_merges(rows):
        section = row_section(row)
        if query.strip() and not _matches(row, section, query):
            continue
        by_section[section].append(row)

    sections: list[HelpSection] = []
    shown: set[str] = set()

    def add(section_id: str, badge: str = "") -> None:
        shown.add(section_id)
        if by_section.get(section_id):
            sections.append(
                HelpSection(
                    SECTION_TITLES[section_id], tuple(by_section[section_id]), badge
                )
            )

    if first:
        add(first, "this screen")
    elif active is not None:
        add(TAB_SECTIONS[active], "this tab")
        if active is TabID.CONTAINERS:
            add(S_PROJECT)
    for section_id in (S_NAVIGATE, S_ACTIONS, S_LOGS):
        add(section_id)

    other_rows: list[HelpRow] = []
    other_hints: list[str] = []
    for section_id in _OTHER_ORDER:
        if section_id in shown:
            continue
        for row in by_section.get(section_id, []):
            other_rows.append(row)
            other_hints.append(_OTHER_HINTS[section_id])
    if other_rows:
        sections.append(
            HelpSection(
                SECTION_TITLES[S_OTHER], tuple(other_rows), hints=tuple(other_hints)
            )
        )
    add(S_APP)
    return sections


def balance_columns(
    sections: Sequence[HelpSection], count: int
) -> list[list[HelpSection]]:
    """Split `sections`, keeping their order, over `count` columns so the tallest
    column is as short as it can be (ties go to the earlier cut)."""
    count = max(1, min(count, len(sections) or 1))
    if not sections:
        return [[]]
    best: tuple[int, tuple[int, ...]] | None = None
    for cuts in combinations(range(1, len(sections)), count - 1):
        edges = (0, *cuts, len(sections))
        tallest = max(
            sum(s.height for s in sections[a:b]) for a, b in zip(edges, edges[1:])
        )
        if best is None or tallest < best[0]:
            best = (tallest, edges)
    assert best is not None
    edges = best[1]
    return [list(sections[a:b]) for a, b in zip(edges, edges[1:])]


# --- Markup --------------------------------------------------------------------


def _description(text: str) -> str:
    """The description in lower case, as the sheet shows it (an acronym or a
    key name in capitals is left alone)."""
    if len(text) > 1 and text[1].isupper():
        return text
    return text[:1].lower() + text[1:]


def _chip(p: Palette, label: str, danger: bool) -> str:
    if danger:
        tint = blend(p.error, p.background, 0.15)
        return f"[bold {p.error} on {tint}] {escape(label)} [/]"
    return key_chip(p, label)


def _chips(row: HelpRow, p: Palette) -> tuple[str, int]:
    """The row's key chips (and their width in cells)."""
    labels = row_keys(row)
    danger = is_destructive(row)
    markup = " ".join(_chip(p, label, danger) for label in labels)
    width = sum(len(label) + 2 for label in labels) + len(labels) - 1
    return markup, width


def key_column_width(sections: Iterable[HelpSection], p: Palette) -> int:
    """Width of the key column: the widest chip group among `sections`."""
    return max(
        (_chips(row, p)[1] for section in sections for row in section.rows),
        default=0,
    )


def section_markup(
    section: HelpSection, p: Palette, key_width: int, rule_width: int
) -> SafeMarkup:
    """Heading (with its badge), a rule, then `chips  description  · hint`."""
    heading = f"[bold {p.accent}]{escape(section.title)}[/]"
    if section.badge:
        heading += "  " + pill(p, section.badge, "accent")
    lines = [heading, fg(p, "faint", "─" * rule_width)]
    for i, row in enumerate(section.rows):
        chips, width = _chips(row, p)
        hint = section.hints[i] if section.hints else ""
        tail = fg(p, "muted", f" · {hint}") if hint else ""
        lines.append(
            f"{chips}{' ' * (key_width - width + 2)}"
            f"{fg(p, 'foreground', _description(row.description))}{tail}"
        )
    return SafeMarkup("\n".join(lines))


def column_markups(
    columns: Sequence[Sequence[HelpSection]], p: Palette, rule_width: int
) -> list[SafeMarkup]:
    """One markup block per column, sections separated by a blank line, every
    column using the same key width."""
    key_width = key_column_width((s for col in columns for s in col), p)
    return [
        SafeMarkup(
            "\n\n".join(section_markup(s, p, key_width, rule_width) for s in col)
        )
        for col in columns
    ]


def legend_markup(p: Palette) -> SafeMarkup:
    """`d destructive, asks first   s normal`, the key to the red chips."""
    danger = _chip(p, "d", True)
    return SafeMarkup(
        f"{danger}{fg(p, 'muted', ' destructive, asks first   ')}"
        f"{key_chip(p, 's')}{fg(p, 'muted', ' normal')}"
    )
