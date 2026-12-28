"""Unit tests for core/state/prune — candidates, selection, plan and report.
Plain pytest, no Textual app."""

import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from docksurf_py.core.docker.format import _parse_system_df
from docksurf_py.core.models import (
    BuildCacheEntry,
    CommandErrorKind,
    CommandResult,
    DockerSnapshot,
    Image,
    Network,
    NetworkEndpoint,
    SystemDf,
    Volume,
)
from docksurf_py.core.state.ops import Refusal
from docksurf_py.core.state.prune import (
    BUILD_CACHE,
    CONTAINERS,
    DANGLING,
    NETWORKS,
    UNUSED_IMAGES,
    VOLUMES,
    Candidate,
    PruneState,
    build_candidates,
    parse_docker_duration,
    plan_prune,
    reclaimed_between,
    run_prune,
)
from tests.test_compose import make_container

NOW = datetime(2026, 11, 6, tzinfo=timezone.utc)


def _ago(days: float) -> str:
    return (NOW - timedelta(days=days)).isoformat()


def _image(
    repo: str, tag: str, *, id: str = "sha256:aaa", size: int = 100, used_by=()
) -> Image:
    return Image(
        id=id,
        repository=repo,
        tag=tag,
        size_bytes=size,
        is_dangling=repo == "<none>",
        used_by=list(used_by),
        created=_ago(10),
    )


def _volume(name: str, *, used_by=(), labels=None, created: str = "") -> Volume:
    return Volume(name, "local", "/m", list(used_by), labels or {}, created=created)


def _network(name: str, *, used_by=(), endpoints=()) -> Network:
    return Network(
        id=name,
        name=name,
        driver="bridge",
        subnet="",
        gateway="",
        scope="local",
        used_by=list(used_by),
        endpoints=list(endpoints),
        created=_ago(40),
    )


def _snapshot() -> DockerSnapshot:
    stopped = replace(make_container("old", running=False), exited_hint="9 days ago")
    return DockerSnapshot(
        containers=[
            make_container("live", running=True),
            stopped,
        ],
        images=[
            _image("<none>", "<none>", id="sha256:dang", size=50),
            _image("nginx", "latest", id="sha256:ngx", size=200),
            _image("nginx", "1.25", id="sha256:ngx", size=200),
            _image("busybox", "latest", id="sha256:bb", size=10, used_by=["live"]),
        ],
        volumes=[
            _volume("named_data", created=_ago(60)),
            _volume("a" * 64),
            _volume("mounted", used_by=["live"]),
        ],
        networks=[
            _network("bridge"),
            _network("orphan_net"),
            _network("attached", endpoints=[NetworkEndpoint("live")]),
            _network("used_net", used_by=["live"]),
        ],
    )


def _df() -> SystemDf:
    return SystemDf(
        entries=[],
        total_size=0,
        total_reclaimable=0,
        build_cache=[
            BuildCacheEntry("c1", "regular", "RUN make", 1000, False, _ago(40)),
            BuildCacheEntry("c2", "regular", "COPY . .", 500, False, _ago(2)),
            BuildCacheEntry("c3", "regular", "in use", 900, True, _ago(1)),
        ],
        container_sizes={"old": 12},
    )


class TestParsing(unittest.TestCase):
    def test_docker_durations(self) -> None:
        self.assertEqual(parse_docker_duration("5 hours ago"), 5 * 3600)
        self.assertEqual(parse_docker_duration("About an hour ago"), 3600)
        self.assertEqual(parse_docker_duration("Less than a second ago"), 0)
        self.assertEqual(parse_docker_duration("2 weeks ago"), 14 * 86400)
        self.assertIsNone(parse_docker_duration("whenever"))

    def test_df_parse_carries_build_cache_and_sizes(self) -> None:
        raw = {
            "Containers": [{"Id": "abc" * 10, "State": "exited", "SizeRw": 7}],
            "Volumes": [
                {"Name": "v1", "UsageData": {"Size": 5, "RefCount": 0}},
                {"Name": "v2", "UsageData": {"Size": -1, "RefCount": 0}},
            ],
            "BuildCache": [
                {"ID": "b1", "Type": "regular", "Size": 9, "InUse": False},
            ],
        }
        df = _parse_system_df(raw)
        self.assertEqual(df.container_sizes, {"abcabcabcabc": 7})
        self.assertEqual(df.volume_sizes, {"v1": 5})
        self.assertEqual([b.id for b in df.build_cache], ["b1"])
        self.assertIsNone(df.disk_bytes)  # no LayersSize in the payload

    def test_df_disk_bytes_counts_shared_layers_once(self) -> None:
        # Two images sharing a 400B base: per-image sizes sum to 1000, but the
        # layers on disk are 600.
        raw = {
            "LayersSize": 600,
            "Images": [{"Size": 500, "Containers": 0}, {"Size": 500}],
            "Containers": [{"Id": "c" * 12, "SizeRw": 7}],
            "Volumes": [{"Name": "v", "UsageData": {"Size": 5, "RefCount": 1}}],
            "BuildCache": [{"ID": "b", "Size": 9}],
        }
        df = _parse_system_df(raw)
        self.assertEqual(df.total_size, 1000 + 7 + 5 + 9)
        self.assertEqual(df.disk_bytes, 600 + 7 + 5 + 9)


class TestCandidates(unittest.TestCase):
    def setUp(self) -> None:
        self.cands = build_candidates(_snapshot(), {"named_data": 300}, _df(), NOW)

    def test_each_target_lists_only_what_a_prune_could_remove(self) -> None:
        names = {t: [c.name for c in cs] for t, cs in self.cands.items()}
        self.assertEqual(names[CONTAINERS], ["old"])
        self.assertEqual(len(names[DANGLING]), 1)
        self.assertEqual(sorted(names[UNUSED_IMAGES]), ["nginx:1.25", "nginx:latest"])
        self.assertEqual(names[NETWORKS], ["orphan_net"])
        self.assertEqual(sorted(names[VOLUMES]), sorted(["named_data", "a" * 64]))
        self.assertEqual(sorted(names[BUILD_CACHE]), ["COPY . .", "RUN make"])

    def test_volume_size_unknown_until_loaded(self) -> None:
        by_name = {c.name: c for c in self.cands[VOLUMES]}
        self.assertEqual(by_name["named_data"].size_bytes, 300)
        self.assertIsNone(by_name["a" * 64].size_bytes)
        self.assertTrue(by_name["a" * 64].anonymous)


class TestState(unittest.TestCase):
    def setUp(self) -> None:
        self.state = PruneState(
            build_candidates(_snapshot(), {"named_data": 300}, _df(), NOW)
        )

    def test_defaults_tick_safe_targets_and_anonymous_volumes_only(self) -> None:
        self.assertEqual(self.state.target_state(CONTAINERS), "all")
        self.assertEqual(self.state.target_state(NETWORKS), "all")
        self.assertEqual(self.state.target_state(BUILD_CACHE), "all")
        self.assertEqual(self.state.target_state(UNUSED_IMAGES), "none")
        self.assertEqual(self.state.target_state(VOLUMES), "some")
        self.assertEqual([c.anonymous for c in self.state.selected(VOLUMES)], [True])

    def test_toggle_target_and_item(self) -> None:
        self.state.toggle_target(UNUSED_IMAGES)
        self.assertEqual(self.state.target_state(UNUSED_IMAGES), "all")
        self.state.toggle_target(UNUSED_IMAGES)
        self.assertEqual(self.state.target_state(UNUSED_IMAGES), "none")
        named = next(c for c in self.state.visible(VOLUMES) if not c.anonymous)
        self.state.toggle_item(named)
        self.assertEqual(self.state.target_state(VOLUMES), "all")

    def test_age_filter_hides_young_items_and_unknown_ages(self) -> None:
        self.assertEqual(self.state.cycle_age(), 7)
        self.assertEqual([c.name for c in self.state.visible(CONTAINERS)], ["old"])
        self.assertEqual([c.name for c in self.state.visible(VOLUMES)], ["named_data"])
        self.assertEqual(self.state.cycle_age(), 30)
        self.assertEqual([c.name for c in self.state.visible(CONTAINERS)], [])
        self.assertEqual(
            [c.name for c in self.state.visible(BUILD_CACHE)], ["RUN make"]
        )
        self.assertIsNone(self.state.cycle_age())

    def test_summary_counts_and_estimates(self) -> None:
        s = self.state.summary()
        self.assertEqual(
            s.counts,
            {CONTAINERS: 1, DANGLING: 1, NETWORKS: 1, VOLUMES: 1, BUILD_CACHE: 2},
        )
        self.assertEqual(s.estimated_bytes, 12 + 50 + 1500)
        self.assertEqual(
            s.unknown_sizes, 1
        )  # the anonymous volume; networks have no size
        self.assertTrue(s.has_data_loss)

    def test_image_counts_only_when_every_tag_is_ticked(self) -> None:
        first, second = self.state.visible(UNUSED_IMAGES)
        base = self.state.summary().estimated_bytes
        self.state.toggle_item(first)
        self.assertEqual(self.state.summary().estimated_bytes, base)  # frees nothing
        self.state.toggle_item(second)
        self.assertEqual(self.state.summary().estimated_bytes, base + 200)

    def test_multi_tag_image_size_counted_once(self) -> None:
        # nginx:latest and nginx:1.25 are one 200B image.
        self.assertEqual(self.state.target_summary(UNUSED_IMAGES).size_bytes, 200)
        first, second = self.state.visible(UNUSED_IMAGES)
        self.state.toggle_item(first)
        self.assertEqual(self.state.selected_bytes(UNUSED_IMAGES), 0)
        self.state.toggle_item(second)
        self.assertEqual(self.state.selected_bytes(UNUSED_IMAGES), 200)

    def test_reconcile_keeps_user_ticks_and_defaults_new_items(self) -> None:
        self.state.select_none(CONTAINERS)
        snap = _snapshot()
        snap.containers.append(
            replace(make_container("newer", running=False), exited_hint="1 day ago")
        )
        self.state.set_candidates(build_candidates(snap, {}, _df(), NOW))
        self.assertEqual(
            {c.name: self.state.is_ticked(c) for c in self.state.visible(CONTAINERS)},
            {"old": False, "newer": True},
        )


def _docker() -> MagicMock:
    docker = MagicMock()
    for name in ("remove_container", "remove_image", "remove_volume", "remove_network"):
        getattr(docker, name).return_value = CommandResult.success()
    docker.prune_build_cache.return_value = CommandResult.success(
        "ok", reclaimed_bytes=1400, removed_count=3
    )
    return docker


class TestSummaryCost(unittest.TestCase):
    def test_the_estimate_reads_each_candidate_a_constant_number_of_times(
        self,
    ) -> None:
        reads: list[int] = []

        class Counted(Candidate):
            def __getattribute__(self, name: str):
                if name == "group":
                    reads.append(1)
                return super().__getattribute__(name)

        cands = [
            Counted(
                UNUSED_IMAGES,
                f"k{n}",
                f"r{n}:t",
                "id",
                10,
                1,
                group=f"g{n}",
                group_total=1,
            )
            for n in range(100)
        ]
        state = PruneState({UNUSED_IMAGES: cands})
        state.select_all(UNUSED_IMAGES)
        reads.clear()
        self.assertEqual(state.summary().estimated_bytes, 1000)
        self.assertLessEqual(len(reads), 5 * len(cands))


class TestPlanAndRun(unittest.TestCase):
    def setUp(self) -> None:
        self.state = PruneState(
            build_candidates(_snapshot(), {"named_data": 300}, _df(), NOW)
        )
        self.docker = _docker()

    def test_run_calls_the_right_delete_per_item(self) -> None:
        plan = plan_prune(self.docker, self.state)
        assert not isinstance(plan, Refusal)
        seen: list[tuple[int, int, str]] = []
        report = run_prune(plan, lambda i, n, label: seen.append((i, n, label)))
        self.docker.remove_container.assert_called_once_with("old", force=False)
        self.docker.remove_network.assert_called_once_with("orphan_net")
        self.docker.remove_volume.assert_called_once_with("a" * 64)
        self.docker.remove_image.assert_called_once_with("sha256:dang", force=False)
        self.docker.prune_build_cache.assert_called_once_with(None)
        self.assertEqual([s[:2] for s in seen], [(i, 5) for i in range(1, 6)])
        # The build cache counts what the daemon deleted (3), not the 2
        # candidates the preview listed.
        self.assertEqual(report.removed, 1 + 1 + 1 + 1 + 3)
        self.assertTrue(all(r.ok for r in report.results))
        cache = report.results[-1]
        self.assertEqual(cache.reclaimed_bytes, 1400)
        self.assertEqual(cache.removed, 3)

    def test_cache_count_falls_back_to_candidates_without_daemon_count(self) -> None:
        self.docker.prune_build_cache.return_value = CommandResult.success("ok")
        plan = plan_prune(self.docker, self.state)
        assert not isinstance(plan, Refusal)
        self.assertEqual(run_prune(plan).results[-1].removed, 2)

    def test_age_filter_becomes_the_cache_until_hours(self) -> None:
        self.state.cycle_age()  # 7 days
        plan = plan_prune(self.docker, self.state)
        assert not isinstance(plan, Refusal)
        run_prune(plan)
        self.docker.prune_build_cache.assert_called_once_with(7 * 24)

    def test_in_use_failure_is_skipped_not_failed(self) -> None:
        self.docker.remove_volume.return_value = CommandResult.failure(
            "volume is in use", kind=CommandErrorKind.IN_USE
        )
        plan = plan_prune(self.docker, self.state)
        assert not isinstance(plan, Refusal)
        volumes = run_prune(plan).results[3]
        self.assertEqual(volumes.removed, 0)
        self.assertEqual(volumes.skipped, [("a" * 64, "attached since preview")])
        self.assertEqual(volumes.failed, [])


class TestReport(unittest.TestCase):
    def test_reclaimed_between_df_readings(self) -> None:
        def df(size: int) -> SystemDf:
            entry = MagicMock()
            return SystemDf([entry], size, 0)

        self.assertEqual(reclaimed_between(df(100), df(40)), 60)
        self.assertEqual(reclaimed_between(df(40), df(100)), 0)
        self.assertIsNone(reclaimed_between(None, df(1)))
        self.assertIsNone(reclaimed_between(SystemDf([], 0, 0), df(1)))

    def test_reclaimed_between_prefers_layer_deduplicated_disk(self) -> None:
        # Removing a 500B image that shares 400B with a kept image: per-image
        # totals drop by 500, but only 100 left the disk.
        entry = MagicMock()
        before = SystemDf([entry], 1000, 0, disk_bytes=600)
        after = SystemDf([entry], 500, 0, disk_bytes=500)
        self.assertEqual(reclaimed_between(before, after), 100)
        # Either reading without it: fall back to the per-image totals.
        self.assertEqual(reclaimed_between(before, SystemDf([entry], 500, 0)), 500)
