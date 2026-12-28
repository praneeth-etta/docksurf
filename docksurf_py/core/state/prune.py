"""The Prune screen's decisions: what each target could remove, what the user has
ticked, what a prune run would do, and how it went.

Pure and synchronous. `build_candidates` turns a snapshot (plus the on-demand
`system_df`/volume sizes) into per-target candidate lists, `PruneState` holds the
ticks, age filter and totals, `plan_prune` turns the ticks into delete jobs built
from the same planners the tabs use, and `run_prune` runs them (blocking: call it
from a worker thread) into a `PruneReport`. Nothing here notifies or prompts.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping

from docksurf_py.core.docker.format import _parse_docker_ts
from docksurf_py.core.models import (
    CommandErrorKind,
    CommandResult,
    DockerSnapshot,
    SystemDf,
)
from docksurf_py.core.render.volumes import is_anonymous, volume_project
from docksurf_py.core.service import DockerService
from docksurf_py.core.state.ops import (
    BUILTIN_NETWORKS,
    BulkJob,
    Refusal,
    bind_delete_command,
    plan_container_delete,
    plan_image_delete,
    plan_network_delete,
    plan_volume_delete,
)

# --- Targets -------------------------------------------------------------------

CONTAINERS = "containers"
DANGLING = "dangling"
UNUSED_IMAGES = "unused_images"
NETWORKS = "networks"
VOLUMES = "volumes"
BUILD_CACHE = "build_cache"

# Risk levels, in the words the targets panel shows after the glyph.
SAFE = "safe"  # nothing of value is lost
REPULL = "repull"  # removable, but the image has to be pulled again
DATA = "data"  # deleting loses data for good


@dataclass(frozen=True)
class TargetSpec:
    key: str
    label: str
    risk: str
    noun: str  # singular, for the "selected" strip
    plural: str
    # False: Docker can only clear the whole target (build cache), so items
    # can't be ticked one by one.
    per_item: bool = True
    # False: the target has no size to speak of (networks), so a missing size is
    # not "still loading".
    sized: bool = True


TARGETS: tuple[TargetSpec, ...] = (
    TargetSpec(CONTAINERS, "Stopped containers", SAFE, "container", "containers"),
    TargetSpec(DANGLING, "Dangling images", SAFE, "dangling image", "dangling images"),
    TargetSpec(UNUSED_IMAGES, "Unused images", REPULL, "image", "images"),
    TargetSpec(NETWORKS, "Unused networks", SAFE, "network", "networks", sized=False),
    TargetSpec(VOLUMES, "Orphaned volumes", DATA, "volume", "volumes"),
    TargetSpec(
        BUILD_CACHE,
        "Build cache",
        SAFE,
        "cache entry",
        "cache entries",
        per_item=False,
    ),
)
TARGET_BY_KEY: dict[str, TargetSpec] = {t.key: t for t in TARGETS}

# The age filter cycles through these (days; None = no filter).
AGE_STEPS: tuple[int | None, ...] = (None, 7, 30)

_DAY = 86400


# --- Candidates ----------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    """One thing a prune could remove.

    `key` is unique inside its target. `size_bytes` is None while unknown (a
    volume whose size hasn't been computed yet). `age_seconds` is None when the
    daemon gave no usable timestamp (such an item never passes an age filter).
    `group`/`group_total` tie the tags of one image together: removing a tag only
    frees disk once every tag of that image is gone.
    """

    target: str
    key: str
    name: str
    detail: str
    size_bytes: int | None
    age_seconds: int | None
    item: Any = None
    anonymous: bool = False
    group: str = ""
    group_total: int = 1


_HINT_UNITS = {
    "second": 1,
    "minute": 60,
    "hour": 3600,
    "day": _DAY,
    "week": 7 * _DAY,
    "month": 30 * _DAY,
    "year": 365 * _DAY,
}
_HINT_RE = re.compile(
    r"^(?:about\s+)?(?P<n>\d+|a|an|less than a)\s+"
    r"(?P<unit>second|minute|hour|day|week|month|year)s?(?:\s+ago)?$",
    re.IGNORECASE,
)


def parse_docker_duration(text: str) -> int | None:
    """Seconds in Docker's human duration ("5 hours ago", "About an hour ago",
    "Less than a second ago"), or None when it isn't one."""
    match = _HINT_RE.match(text.strip())
    if not match:
        return None
    count = match["n"].lower()
    n = int(count) if count.isdigit() else (0 if count == "less than a" else 1)
    return n * _HINT_UNITS[match["unit"].lower()]


def age_since(timestamp: str, now: datetime) -> int | None:
    """Seconds between a Docker RFC3339 timestamp and `now`; None when it's
    blank, the zero time, or unparsable."""
    if not timestamp or timestamp.startswith("0001"):
        return None
    parsed = _parse_docker_ts(timestamp)
    if parsed is None:
        return None
    return max(int((now - parsed).total_seconds()), 0)


def _short_id(image_id: str) -> str:
    return image_id.removeprefix("sha256:")[:12]


_STOPPED_STATES = frozenset({"exited", "dead", "created"})


def build_candidates(
    snapshot: DockerSnapshot,
    volume_sizes: Mapping[str, int],
    df: SystemDf | None,
    now: datetime | None = None,
) -> dict[str, list[Candidate]]:
    """Every target's candidates. `df` None (not fetched yet) leaves the
    container sizes and the build cache unknown/empty; the caller marks the build
    cache pending."""
    now = now or datetime.now(timezone.utc)
    out: dict[str, list[Candidate]] = {t.key: [] for t in TARGETS}
    container_sizes = df.container_sizes if df else {}

    for c in snapshot.containers:
        if c.state not in _STOPPED_STATES:
            continue
        age = parse_docker_duration(c.exited_hint) if c.exited_hint else None
        if age is None:
            age = age_since(c.created, now)
        out[CONTAINERS].append(
            Candidate(
                CONTAINERS,
                c.id,
                c.name,
                c.image_name,
                container_sizes.get(c.id),
                age,
                item=c,
            )
        )

    tags_per_image = Counter(i.id for i in snapshot.images if not i.used_by)
    for img in snapshot.images:
        if img.used_by:
            continue
        age = age_since(img.created, now)
        if img.is_dangling:
            out[DANGLING].append(
                Candidate(
                    DANGLING,
                    img.id,
                    _short_id(img.id),
                    "<none>",
                    img.size_bytes,
                    age,
                    item=img,
                )
            )
        else:
            out[UNUSED_IMAGES].append(
                Candidate(
                    UNUSED_IMAGES,
                    f"{img.id}|{img.repository}:{img.tag}",
                    f"{img.repository}:{img.tag}",
                    _short_id(img.id),
                    img.size_bytes,
                    age,
                    item=img,
                    group=img.id,
                    group_total=tags_per_image[img.id],
                )
            )

    for net in snapshot.networks:
        if net.used_by or net.endpoints or net.name in BUILTIN_NETWORKS:
            continue
        out[NETWORKS].append(
            Candidate(
                NETWORKS,
                net.name,
                net.name,
                net.driver,
                None,
                age_since(net.created, now),
                item=net,
            )
        )

    for vol in snapshot.volumes:
        if vol.used_by:
            continue
        out[VOLUMES].append(
            Candidate(
                VOLUMES,
                vol.name,
                vol.name,
                volume_project(vol),
                volume_sizes.get(vol.name),
                age_since(vol.created, now),
                item=vol,
                anonymous=is_anonymous(vol),
            )
        )

    if df:
        for entry in df.build_cache:
            if entry.in_use:
                continue
            age = age_since(entry.last_used or entry.created, now)
            out[BUILD_CACHE].append(
                Candidate(
                    BUILD_CACHE,
                    entry.id,
                    entry.description or entry.id[:12],
                    entry.kind,
                    entry.size_bytes,
                    age,
                    item=entry,
                )
            )
    return out


def default_selected(c: Candidate) -> bool:
    """Whether a candidate starts ticked: safe targets yes, re-pullable images
    no, and of the volumes only the anonymous ones (named ones usually hold data
    the user meant to keep)."""
    risk = TARGET_BY_KEY[c.target].risk
    if risk == SAFE:
        return True
    if c.target == VOLUMES:
        return c.anonymous
    return False


# --- Selection state -----------------------------------------------------------

CandidateKey = tuple[str, str]  # (target, candidate key)


@dataclass(frozen=True)
class TargetSummary:
    """What the targets panel shows for a target: how many candidates pass the
    age filter, their known size and how many sizes are still unknown."""

    count: int
    size_bytes: int
    unknown: int


@dataclass(frozen=True)
class SelectionSummary:
    """The "selected" strip: ticked counts per target and the disk they free."""

    counts: dict[str, int]
    estimated_bytes: int
    unknown_sizes: int
    has_data_loss: bool

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    @property
    def is_empty(self) -> bool:
        return self.total == 0


class PruneState:
    """Candidates per target, the user's ticks, the age filter and the totals.

    A tick that is hidden by the age filter stays remembered but doesn't count:
    the selection is always the ticks that are currently visible.
    """

    def __init__(
        self,
        candidates: Mapping[str, list[Candidate]] | None = None,
        pending: Iterable[str] = (),
    ) -> None:
        self.candidates: dict[str, list[Candidate]] = {t.key: [] for t in TARGETS}
        self.pending: frozenset[str] = frozenset(pending)
        self.age_days: int | None = None
        self._ticked: set[CandidateKey] = set()
        self._seen: set[CandidateKey] = set()
        if candidates:
            self.set_candidates(candidates, pending)

    # --- Data ----------------------------------------------------------------

    def set_candidates(
        self, candidates: Mapping[str, list[Candidate]], pending: Iterable[str] = ()
    ) -> None:
        """Replace the candidates (a refresh, or sizes/df arriving). Ticks the
        user made are kept; candidates never seen before get their default."""
        self.pending = frozenset(pending)
        self.candidates = {t.key: list(candidates.get(t.key, ())) for t in TARGETS}
        present: set[CandidateKey] = set()
        for target, items in self.candidates.items():
            for c in items:
                key = (target, c.key)
                present.add(key)
                if key not in self._seen:
                    self._seen.add(key)
                    if default_selected(c):
                        self._ticked.add(key)
        self._ticked &= present
        self._seen &= present

    # --- Views ---------------------------------------------------------------

    def visible(self, target: str) -> list[Candidate]:
        """The target's candidates that pass the age filter, largest first
        (unknown sizes last, then by name)."""
        items = self.candidates[target]
        if self.age_days is not None:
            limit = self.age_days * _DAY
            items = [c for c in items if c.age_seconds and c.age_seconds >= limit]
        return sorted(
            items,
            key=lambda c: (c.size_bytes is None, -(c.size_bytes or 0), c.name),
        )

    def is_ticked(self, c: Candidate) -> bool:
        return (c.target, c.key) in self._ticked

    def target_state(self, target: str) -> str:
        """`all`, `some` or `none` of the visible candidates ticked."""
        items = self.visible(target)
        ticked = sum(1 for c in items if self.is_ticked(c))
        if not items or ticked == 0:
            return "none"
        return "all" if ticked == len(items) else "some"

    def target_summary(self, target: str) -> TargetSummary:
        """Count, size and unknown-size count of the visible candidates. An
        image with several tags is one candidate per tag but its size is
        counted once."""
        items = self.visible(target)
        known = 0
        unknown = 0
        groups: set[str] = set()
        for c in items:
            if c.size_bytes is None:
                unknown += 1
            elif not c.group:
                known += c.size_bytes
            elif c.group not in groups:
                groups.add(c.group)
                known += c.size_bytes
        return TargetSummary(len(items), known, unknown)

    def selected(self, target: str) -> list[Candidate]:
        return [c for c in self.visible(target) if self.is_ticked(c)]

    def selected_bytes(self, target: str) -> int:
        """Disk the target's ticked candidates would free (an image counted
        once, and only when all its tags are ticked), as the summary strip
        counts it."""
        return _estimate_bytes(self.selected(target))

    def summary(self) -> SelectionSummary:
        counts: dict[str, int] = {}
        estimated = 0
        unknown = 0
        for spec in TARGETS:
            chosen = self.selected(spec.key)
            if not chosen:
                continue
            counts[spec.key] = len(chosen)
            estimated += _estimate_bytes(chosen)
            if spec.sized:
                unknown += sum(1 for c in chosen if c.size_bytes is None)
        return SelectionSummary(counts, estimated, unknown, VOLUMES in counts)

    # --- Changes -------------------------------------------------------------

    def cycle_age(self) -> int | None:
        """Next age filter step (all → 7d → 30d → all); returns the new value."""
        i = AGE_STEPS.index(self.age_days)
        self.age_days = AGE_STEPS[(i + 1) % len(AGE_STEPS)]
        return self.age_days

    def toggle_item(self, c: Candidate) -> None:
        """Tick/untick one item. A whole-target-only item (build cache) toggles
        its entire target instead."""
        if not TARGET_BY_KEY[c.target].per_item:
            self.toggle_target(c.target)
            return
        key = (c.target, c.key)
        self._ticked.symmetric_difference_update({key})

    def toggle_target(self, target: str) -> None:
        """All visible ticked → untick them; otherwise tick them all."""
        if self.target_state(target) == "all":
            self._set_target(target, False)
        else:
            self._set_target(target, True)

    def select_all(self, target: str) -> None:
        self._set_target(target, True)

    def select_none(self, target: str) -> None:
        self._set_target(target, False)

    def select_all_safe(self) -> None:
        """Tick everything in the targets whose risk is `safe`."""
        for spec in TARGETS:
            if spec.risk == SAFE:
                self._set_target(spec.key, True)

    def _set_target(self, target: str, ticked: bool) -> None:
        for c in self.visible(target):
            key = (c.target, c.key)
            if ticked:
                self._ticked.add(key)
            else:
                self._ticked.discard(key)


def _estimate_bytes(chosen: list[Candidate]) -> int:
    """Disk freed by removing `chosen`: their known sizes, counting an image only
    once and only when every tag it carries is among them (an untagged tag of a
    still-tagged image frees nothing)."""
    total = 0
    by_group: Counter[str] = Counter()
    group_size: dict[str, int] = {}
    group_total: dict[str, int] = {}
    for c in chosen:
        if c.size_bytes is None:
            continue
        if c.group:
            by_group[c.group] += 1
            group_size[c.group] = c.size_bytes
            group_total[c.group] = c.group_total
        else:
            total += c.size_bytes
    for group, n in by_group.items():
        if n >= group_total[group]:
            total += group_size[group]
    return total


# --- Plan ----------------------------------------------------------------------


@dataclass(frozen=True)
class TargetPlan:
    """The jobs for one target, in the order they run."""

    target: str
    candidates: tuple[Candidate, ...]
    jobs: tuple[BulkJob, ...]
    estimated_bytes: int
    # Candidates left out of the run up front (e.g. a volume mounted since the
    # preview): (name, reason).
    skipped: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class PrunePlan:
    targets: tuple[TargetPlan, ...]

    @property
    def estimated_bytes(self) -> int:
        return sum(t.estimated_bytes for t in self.targets)

    @property
    def job_count(self) -> int:
        return sum(len(t.jobs) for t in self.targets)


def plan_prune(docker: DockerService, state: PruneState) -> PrunePlan | Refusal:
    """The jobs for everything ticked: one delete per item, built from the same
    planners the tabs use, except the build cache, which is a single call."""
    plans: list[TargetPlan] = []
    for spec in TARGETS:
        chosen = state.selected(spec.key)
        if not chosen:
            continue
        jobs: list[BulkJob] = []
        kept: list[Candidate] = []
        skipped: list[tuple[str, str]] = []
        if spec.key == BUILD_CACHE:
            hours = state.age_days * 24 if state.age_days else None
            jobs.append(
                (
                    (BUILD_CACHE, "all"),
                    spec.label,
                    _cache_command(docker, hours),
                )
            )
            kept = chosen
        else:
            for c in chosen:
                planned = _delete_plan(docker, c)
                if isinstance(planned, Refusal):
                    skipped.append((c.name, "in use"))
                    continue
                jobs.append(
                    (
                        (c.target, c.key),
                        c.name,
                        bind_delete_command(planned, False),
                    )
                )
                kept.append(c)
        if jobs or skipped:
            plans.append(
                TargetPlan(
                    spec.key,
                    tuple(kept),
                    tuple(jobs),
                    _estimate_bytes(kept),
                    tuple(skipped),
                )
            )
    plan = PrunePlan(tuple(plans))
    if plan.job_count == 0:
        return Refusal(
            "Nothing selected to prune"
            if not plans
            else "Everything selected is in use"
        )
    return plan


def _cache_command(
    docker: DockerService, hours: int | None
) -> Callable[[], CommandResult]:
    return lambda: docker.prune_build_cache(hours)


def _delete_plan(docker: DockerService, c: Candidate) -> Any:
    if c.target == CONTAINERS:
        return plan_container_delete(docker, c.item) or Refusal("not a container")
    if c.target in (DANGLING, UNUSED_IMAGES):
        return plan_image_delete(docker, c.item)
    if c.target == NETWORKS:
        return plan_network_delete(docker, c.item)
    return plan_volume_delete(docker, c.item)


# --- Run and report --------------------------------------------------------------


@dataclass
class TargetResult:
    target: str
    label: str
    removed: int = 0
    reclaimed_bytes: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)  # (name, message)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (name, reason)

    @property
    def ok(self) -> bool:
        return not self.failed and not self.skipped


@dataclass
class PruneReport:
    results: list[TargetResult] = field(default_factory=list)
    estimated_bytes: int = 0
    # Disk actually freed (`system_df` before minus after); None when either
    # reading failed, in which case only the estimate is shown.
    actual_bytes: int | None = None

    @property
    def removed(self) -> int:
        return sum(r.removed for r in self.results)

    @property
    def reclaimed_bytes(self) -> int:
        """The headline figure: the measured disk if known, else the sum of the
        per-target estimates."""
        if self.actual_bytes is not None:
            return self.actual_bytes
        return sum(r.reclaimed_bytes for r in self.results)


def reclaimed_between(before: SystemDf | None, after: SystemDf | None) -> int | None:
    """Disk freed between two `system_df` readings; None if either is missing.
    Uses the layer-deduplicated `disk_bytes` when both readings have it, since
    `total_size` counts a layer shared by several images once per image."""
    if before is None or after is None or not before.entries or not after.entries:
        return None
    if before.disk_bytes is not None and after.disk_bytes is not None:
        return max(before.disk_bytes - after.disk_bytes, 0)
    return max(before.total_size - after.total_size, 0)


def _skip_reason(target: str, outcome: CommandResult) -> str | None:
    """Why a failed job counts as skipped rather than failed (it is in use now
    or already gone: not an error worth shouting about), or None for a real
    failure."""
    if outcome.kind == CommandErrorKind.IN_USE:
        return (
            "attached since preview"
            if target in (VOLUMES, NETWORKS)
            else "in use since preview"
        )
    if outcome.kind == CommandErrorKind.NOT_FOUND:
        return "already gone"
    return None


def run_prune(
    plan: PrunePlan,
    on_target: Callable[[int, int, str], None] | None = None,
) -> PruneReport:
    """Run every target's jobs in order and tally the outcome. Blocking: call it
    from a worker thread. `on_target(index, total, label)` fires as each target
    starts, for the progress line."""
    report = PruneReport(estimated_bytes=plan.estimated_bytes)
    total = len(plan.targets)
    for index, tp in enumerate(plan.targets, start=1):
        spec = TARGET_BY_KEY[tp.target]
        if on_target:
            on_target(index, total, spec.label)
        result = TargetResult(tp.target, spec.label, skipped=list(tp.skipped))
        removed: list[Candidate] = []
        by_key = {(c.target, c.key): c for c in tp.candidates}
        for key, name, command in tp.jobs:
            outcome = command()
            if outcome.ok:
                if tp.target == BUILD_CACHE:
                    result.removed += (
                        outcome.removed_count
                        if outcome.removed_count is not None
                        else len(tp.candidates)
                    )
                    result.reclaimed_bytes += outcome.reclaimed_bytes
                else:
                    result.removed += 1
                    if key in by_key:
                        removed.append(by_key[key])
            elif (reason := _skip_reason(tp.target, outcome)) is not None:
                result.skipped.append((name, reason))
            else:
                result.failed.append((name, outcome.message))
        if tp.target != BUILD_CACHE:
            result.reclaimed_bytes = _estimate_bytes(removed)
        report.results.append(result)
    return report
