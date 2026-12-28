from dataclasses import dataclass, field
from enum import Enum


class CommandErrorKind(Enum):
    """Categorises why a management command failed, so callers can react
    differently (e.g. re-fetch on a stale not-found) instead of pattern
    matching on an error string.
    """

    NOT_FOUND = "not_found"
    IN_USE = "in_use"
    DAEMON_UNREACHABLE = "daemon_unreachable"
    UNKNOWN = "unknown"


@dataclass(slots=True, frozen=True)
class CommandResult:
    ok: bool
    message: str
    kind: CommandErrorKind | None = None
    # Bytes the daemon says an operation freed (prune calls only; 0 otherwise).
    reclaimed_bytes: int = 0
    # How many items the daemon says a prune call removed (None: not a prune
    # call, or the daemon didn't say).
    removed_count: int | None = None

    @classmethod
    def success(
        cls,
        message: str = "OK",
        reclaimed_bytes: int = 0,
        removed_count: int | None = None,
    ) -> "CommandResult":
        return cls(
            ok=True,
            message=message,
            reclaimed_bytes=reclaimed_bytes,
            removed_count=removed_count,
        )

    @classmethod
    def failure(
        cls, message: str, kind: CommandErrorKind = CommandErrorKind.UNKNOWN
    ) -> "CommandResult":
        return cls(ok=False, message=message, kind=kind)


@dataclass(slots=True, frozen=True)
class PortBinding:
    """One container-port entry from `NetworkSettings.Ports`.

    `host_ip`/`host_port` are empty when the port isn't published to the
    host.
    """

    container_port: str  # Docker's raw "80/tcp" form
    host_ip: str = ""
    host_port: str = ""


@dataclass(slots=True, frozen=True)
class HealthProbe:
    """One entry from `State.Health.Log` — the result of a single healthcheck run.

    `exit_code` is 0 for a passing probe; `output` is the (possibly multi-line)
    stdout/stderr the check emitted.
    """

    start: str
    exit_code: int
    output: str


# Docker Compose writes these labels onto every container it manages.
COMPOSE_PROJECT_LABEL = "com.docker.compose.project"
COMPOSE_SERVICE_LABEL = "com.docker.compose.service"
COMPOSE_CONFIG_FILES_LABEL = "com.docker.compose.project.config_files"
COMPOSE_WORKING_DIR_LABEL = "com.docker.compose.project.working_dir"


@dataclass(slots=True)
class Container:
    id: str
    name: str
    image_id: str
    image_name: str
    status: str
    state: str
    running: bool
    exit_code: int
    health: str
    ports: list[PortBinding]
    mounts: list[str]
    networks: list[str]
    created: str
    labels: dict[str, str]
    # Coarse "how long has this been up" text parsed straight from the list
    # summary's Status field (e.g. "5 minutes"), blank when not running.
    # The precise StartedAt timestamp is only in a full inspect
    # (`ContainerDetail.started_at`), so the table shows this instead.
    uptime_hint: str = ""
    # How long ago it stopped, as Docker words it in the list summary ("5 hours
    # ago", from `Exited (0) 5 hours ago`); blank while running or never run.
    exited_hint: str = ""

    @property
    def compose_project(self) -> str:
        return self.labels.get(COMPOSE_PROJECT_LABEL, "")

    @property
    def compose_service(self) -> str:
        return self.labels.get(COMPOSE_SERVICE_LABEL, "")

    @property
    def compose_config_files(self) -> str:
        return self.labels.get(COMPOSE_CONFIG_FILES_LABEL, "")

    @property
    def compose_working_dir(self) -> str:
        return self.labels.get(COMPOSE_WORKING_DIR_LABEL, "")

    @property
    def is_compose(self) -> bool:
        return bool(self.compose_project)


@dataclass(slots=True, frozen=True)
class ContainerDetail:
    """Detail-pane-only container fields not present in the `/containers/json`, fetched
    by `DockerClient.container_detail`. Unlike `image_platform`, these
    fields are refreshed while a container remains selected because they can
    change over time.
    """

    env: list[str]
    health_log: list[HealthProbe]
    started_at: str
    restart_count: int
    # Network name -> this container's IP on it (`NetworkSettings.Networks`).
    network_ips: dict[str, str] = field(default_factory=dict)
    # `Config.Healthcheck.Interval` in seconds, None without a healthcheck.
    health_interval_s: float | None = None


@dataclass(slots=True)
class Image:
    id: str
    repository: str
    tag: str
    size_bytes: int
    is_dangling: bool
    used_by: list[str]
    created: str


@dataclass(slots=True, frozen=True)
class ImagePlatform:
    """An image's `Architecture` and `Os`, read from an inspect (the image list
    summary carries neither); `"unknown"` for a field the daemon didn't report."""

    architecture: str
    os: str


@dataclass(slots=True, frozen=True)
class ImageLayer:
    """One entry from `image.history()` — a single image layer.

    `created_by` is the build instruction that produced the layer (the raw
    Dockerfile-ish command); `size_bytes` is that layer's on-disk size (0 for
    metadata-only layers). The renderer turns `size_bytes` into a display
    string via `format_size`, same as everywhere else.
    """

    created_by: str
    size_bytes: int
    created: str


@dataclass(slots=True)
class Volume:
    name: str
    driver: str
    mountpoint: str
    used_by: list[str]
    labels: dict[str, str]
    # RFC3339 `CreatedAt` from the volume list; "" when the daemon omits it.
    created: str = ""


@dataclass(slots=True, frozen=True)
class NetworkEndpoint:
    """One container attached to a network (from `Network.attrs["Containers"]`).

    `ipv4`/`mac` are the container's address *within this network*;
    any of them may be empty depending on the network's driver/config.
    """

    container_name: str
    ipv4: str = ""
    mac: str = ""


@dataclass(slots=True)
class Network:
    id: str
    name: str
    driver: str
    subnet: str
    gateway: str
    scope: str
    used_by: list[str]
    endpoints: list[NetworkEndpoint] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)
    created: str = ""


@dataclass(slots=True)
class DockerSnapshot:
    containers: list[Container]
    images: list[Image]
    volumes: list[Volume]
    networks: list[Network]


@dataclass(slots=True)
class ComposeProject:
    """A group of containers sharing a `com.docker.compose.project` label.

    Acts as a header object in the Containers table's row-backing list — it
    occupies a real row index alongside the `Container`s it groups, so the
    focus/detail resolvers can tell a project header from a service row.
    """

    name: str
    containers: list[Container]
    config_files: str
    working_dir: str

    @classmethod
    def from_members(cls, name: str, members: list[Container]) -> "ComposeProject":
        """The config-file and working-dir labels are identical across a
        project's containers, so they come from the first."""
        first = members[0]
        return cls(
            name=name,
            containers=members,
            config_files=first.compose_config_files,
            working_dir=first.compose_working_dir,
        )

    @property
    def total_count(self) -> int:
        return len(self.containers)

    @property
    def running_count(self) -> int:
        return sum(1 for c in self.containers if c.running)


@dataclass(slots=True, frozen=True)
class ContainerStats:
    """One live-usage sample for a single container (from the SDK stats stream).

    Raw values; the renderer turns them into display strings. `cpu_percent` and
    `mem_percent` are 0–100 (or higher for multi-core CPU).
    """

    cpu_percent: float
    mem_used: int
    mem_limit: int
    mem_percent: float
    net_rx: int
    net_tx: int
    blk_read: int
    blk_write: int


@dataclass(slots=True, frozen=True)
class DiskUsageEntry:
    """One row of `docker system df` — a resource category's disk footprint."""

    kind: str  # "Images" / "Containers" / "Local Volumes" / "Build Cache"
    total_count: int
    active_count: int
    size_bytes: int
    reclaimable_bytes: int


@dataclass(slots=True, frozen=True)
class BuildCacheEntry:
    """One build-cache record from `docker system df -v`'s `BuildCache`.

    `last_used` is an RFC3339 timestamp ("" when never used). The Docker API can
    only prune the cache as a whole (optionally by age), never one entry, so
    these are for display and sizing.
    """

    id: str
    kind: str
    description: str
    size_bytes: int
    in_use: bool
    last_used: str = ""
    created: str = ""


@dataclass(slots=True, frozen=True)
class SystemDf:
    """Parsed `docker system df` result: per-category entries plus totals."""

    entries: list[DiskUsageEntry]
    total_size: int
    total_reclaimable: int
    build_cache: list[BuildCacheEntry] = field(default_factory=list)
    # Per-container writable-layer size (keyed by the 12-char container id) and
    # per-volume size, from the same `/system/df` payload. A volume whose size
    # the daemon hasn't computed (-1) is left out.
    container_sizes: dict[str, int] = field(default_factory=dict)
    volume_sizes: dict[str, int] = field(default_factory=dict)
    # Per-image bytes of layers shared with at least one other image (keyed by
    # full image id). An image frees at most `Size - shared` when removed, and
    # at least that once its last tag goes, since shared layers stay on disk
    # until every image using them is gone. Images the daemon didn't report a
    # figure for (a negative `SharedSize`) are left out.
    image_shared_sizes: dict[str, int] = field(default_factory=dict)
    # Disk actually in use, counting layers shared between images once (the
    # payload's `LayersSize` plus containers, volumes and build cache). None
    # when the daemon didn't report `LayersSize`; `total_size` sums each
    # image's full size, so it overstates disk whenever images share layers.
    disk_bytes: int | None = None


@dataclass(slots=True, frozen=True)
class ContextInfo:
    """One Docker CLI context (`docker context ls`)."""

    name: str
    host: str
    is_current: bool


@dataclass(slots=True, frozen=True)
class ContainerTop:
    """Parsed `container.top()` result — one running-process snapshot.

    `titles` are the `ps` column headers; each entry in `processes` is one
    row, positionally aligned with `titles`.
    """

    titles: list[str]
    processes: list[list[str]]
