import subprocess
import sys
import unittest
from unittest.mock import MagicMock, patch

from docksurf_py.core.docker import (
    ComposeBuildStream,
    DockerClient,
    _assign_service_colors,
)
from docksurf_py.core.models import (
    COMPOSE_CONFIG_FILES_LABEL,
    COMPOSE_PROJECT_LABEL,
    COMPOSE_SERVICE_LABEL,
    COMPOSE_WORKING_DIR_LABEL,
    CommandErrorKind,
    ComposeProject,
    Container,
    HealthProbe,
)
from docksurf_py.core.state.tables import group_by_project


def make_container(
    name: str,
    *,
    running: bool = True,
    project: str = "",
    service: str = "",
    config_files: str = "",
    working_dir: str = "",
    health: str = "",
    started_at: str = "",
    restart_count: int = 0,
    health_log: list[HealthProbe] | None = None,
) -> Container:
    labels: dict[str, str] = {}
    if project:
        labels[COMPOSE_PROJECT_LABEL] = project
        labels[COMPOSE_SERVICE_LABEL] = service or name
        labels[COMPOSE_CONFIG_FILES_LABEL] = config_files
        labels[COMPOSE_WORKING_DIR_LABEL] = working_dir
    return Container(
        id=name,
        name=name,
        image_id="img",
        image_name="img:latest",
        status="running" if running else "exited",
        state="running" if running else "exited",
        running=running,
        exit_code=0,
        health=health,
        ports=[],
        mounts=[],
        networks=[],
        created="",
        env=[],
        labels=labels,
        started_at=started_at,
        restart_count=restart_count,
        health_log=health_log or [],
    )


class ContainerComposePropertyTests(unittest.TestCase):
    def test_compose_labels_expose_project_and_service(self) -> None:
        c = make_container(
            "web",
            project="myapp",
            service="web",
            config_files="/srv/myapp/docker-compose.yml",
            working_dir="/srv/myapp",
        )
        self.assertTrue(c.is_compose)
        self.assertEqual(c.compose_project, "myapp")
        self.assertEqual(c.compose_service, "web")
        self.assertEqual(c.compose_config_files, "/srv/myapp/docker-compose.yml")
        self.assertEqual(c.compose_working_dir, "/srv/myapp")

    def test_non_compose_container_has_empty_compose_fields(self) -> None:
        c = make_container("solo")
        self.assertFalse(c.is_compose)
        self.assertEqual(c.compose_project, "")
        self.assertEqual(c.compose_service, "")


class ComposeProjectTests(unittest.TestCase):
    def test_counts_and_all_running(self) -> None:
        project = ComposeProject(
            name="myapp",
            containers=[
                make_container("web", running=True, project="myapp", service="web"),
                make_container("db", running=False, project="myapp", service="db"),
            ],
            config_files="",
            working_dir="",
        )
        self.assertEqual(project.total_count, 2)
        self.assertEqual(project.running_count, 1)
        self.assertFalse(project.all_running)

    def test_all_running_true_when_every_container_up(self) -> None:
        project = ComposeProject(
            name="myapp",
            containers=[make_container("web", running=True, project="myapp")],
            config_files="",
            working_dir="",
        )
        self.assertTrue(project.all_running)


class GroupByProjectTests(unittest.TestCase):
    def test_groups_projects_and_separates_standalone(self) -> None:
        containers = [
            make_container("solo1"),
            make_container("b-web", project="beta", service="web"),
            make_container("a-api", project="alpha", service="api"),
            make_container("a-db", project="alpha", service="db"),
        ]
        projects, standalone = group_by_project(containers)

        # Projects sorted alphabetically by name.
        self.assertEqual([p.name for p in projects], ["alpha", "beta"])
        # Services sorted by service name within a project.
        self.assertEqual(
            [c.compose_service for c in projects[0].containers], ["api", "db"]
        )
        self.assertEqual([c.name for c in standalone], ["solo1"])

    def test_project_metadata_taken_from_first_service(self) -> None:
        containers = [
            make_container(
                "web",
                project="myapp",
                service="web",
                config_files="/srv/myapp/dc.yml",
                working_dir="/srv/myapp",
            )
        ]
        projects, _ = group_by_project(containers)
        self.assertEqual(projects[0].config_files, "/srv/myapp/dc.yml")
        self.assertEqual(projects[0].working_dir, "/srv/myapp")

    def test_no_compose_containers_yields_no_projects(self) -> None:
        projects, standalone = group_by_project(
            [make_container("a"), make_container("b")]
        )
        self.assertEqual(projects, [])
        self.assertEqual(len(standalone), 2)


class AssignServiceColorsTests(unittest.TestCase):
    def test_distinct_services_get_distinct_colors_and_repeat_is_stable(self) -> None:
        colors = _assign_service_colors(["web", "db", "web"])
        self.assertEqual(colors["web"], colors["web"])
        self.assertNotEqual(colors["web"], colors["db"])


class ComposeActionCommandTests(unittest.TestCase):
    def _client(self) -> DockerClient:
        client = DockerClient()
        client._sdk = MagicMock()
        return client

    def test_up_uses_config_files_and_working_dir(self) -> None:
        client = self._client()
        with (
            patch(
                "docksurf_py.core.docker.client.shutil.which",
                return_value="/usr/bin/docker",
            ),
            patch("docksurf_py.core.docker.client.subprocess.run") as run,
        ):
            run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            result = client.compose_action(
                "myapp",
                "up",
                config_files="/srv/myapp/a.yml,/srv/myapp/b.yml",
                working_dir="/srv/myapp",
            )
        cmd = run.call_args.args[0]
        self.assertEqual(
            cmd,
            [
                "docker",
                "compose",
                "-f",
                "/srv/myapp/a.yml",
                "-f",
                "/srv/myapp/b.yml",
                "-p",
                "myapp",
                "up",
                "-d",
            ],
        )
        self.assertEqual(run.call_args.kwargs["cwd"], "/srv/myapp")
        self.assertTrue(result.ok)

    def test_stop_uses_project_name_only(self) -> None:
        client = self._client()
        with (
            patch(
                "docksurf_py.core.docker.client.shutil.which",
                return_value="/usr/bin/docker",
            ),
            patch("docksurf_py.core.docker.client.subprocess.run") as run,
        ):
            run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            client.compose_action("myapp", "stop")
        cmd = run.call_args.args[0]
        self.assertEqual(cmd, ["docker", "compose", "-p", "myapp", "stop"])
        self.assertIsNone(run.call_args.kwargs["cwd"])

    def test_missing_docker_cli_is_daemon_unreachable(self) -> None:
        client = self._client()
        with patch("docksurf_py.core.docker.client.shutil.which", return_value=None):
            result = client.compose_action("myapp", "down")
        self.assertFalse(result.ok)
        self.assertEqual(result.kind, CommandErrorKind.DAEMON_UNREACHABLE)

    def test_nonzero_exit_reports_failure_with_stderr(self) -> None:
        client = self._client()
        with (
            patch(
                "docksurf_py.core.docker.client.shutil.which",
                return_value="/usr/bin/docker",
            ),
            patch("docksurf_py.core.docker.client.subprocess.run") as run,
        ):
            run.return_value = MagicMock(
                returncode=1, stdout="", stderr="no such project"
            )
            result = client.compose_action("myapp", "down")
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "no such project")
        self.assertEqual(result.kind, CommandErrorKind.UNKNOWN)


class ComposeRebuildCommandTests(unittest.TestCase):
    def _client(self) -> DockerClient:
        client = DockerClient()
        client._sdk = MagicMock()
        return client

    def test_rebuild_builds_scoped_up_command(self) -> None:
        client = self._client()
        stream = client.stream_compose_rebuild(
            "myapp",
            "web",
            config_files="/srv/myapp/a.yml,/srv/myapp/b.yml",
            working_dir="/srv/myapp",
        )
        self.assertEqual(
            stream._cmd,
            [
                "docker",
                "compose",
                "-f",
                "/srv/myapp/a.yml",
                "-f",
                "/srv/myapp/b.yml",
                "-p",
                "myapp",
                "up",
                "-d",
                "--build",
                "--no-deps",
                "web",
            ],
        )
        self.assertEqual(stream._cwd, "/srv/myapp")
        # Plain BuildKit progress is forced via env, not a CLI flag — `compose
        # up` rejects `--progress`.
        self.assertEqual(stream._env["BUILDKIT_PROGRESS"], "plain")

    def test_buildable_services_parses_build_sections(self) -> None:
        client = self._client()
        config = (
            '{"services": {'
            '"web": {"build": {"context": "."}}, '
            '"db": {"image": "postgres:16"}, '
            '"worker": {"build": "./worker"}}}'
        )
        with (
            patch(
                "docksurf_py.core.docker.client.shutil.which",
                return_value="/usr/bin/docker",
            ),
            patch("docksurf_py.core.docker.client.subprocess.run") as run,
        ):
            run.return_value = MagicMock(returncode=0, stdout=config, stderr="")
            services = client.compose_buildable_services("myapp")
        self.assertEqual(services, {"web", "worker"})

    def test_buildable_services_none_when_docker_missing(self) -> None:
        client = self._client()
        with patch("docksurf_py.core.docker.client.shutil.which", return_value=None):
            self.assertIsNone(client.compose_buildable_services("myapp"))

    def test_buildable_services_none_on_nonzero_exit(self) -> None:
        client = self._client()
        with (
            patch(
                "docksurf_py.core.docker.client.shutil.which",
                return_value="/usr/bin/docker",
            ),
            patch("docksurf_py.core.docker.client.subprocess.run") as run,
        ):
            run.return_value = MagicMock(returncode=1, stdout="", stderr="boom")
            self.assertIsNone(client.compose_buildable_services("myapp"))

    def test_buildable_services_none_on_bad_json(self) -> None:
        client = self._client()
        with (
            patch(
                "docksurf_py.core.docker.client.shutil.which",
                return_value="/usr/bin/docker",
            ),
            patch("docksurf_py.core.docker.client.subprocess.run") as run,
        ):
            run.return_value = MagicMock(returncode=0, stdout="not json", stderr="")
            self.assertIsNone(client.compose_buildable_services("myapp"))


class UndecodableOutputTests(unittest.TestCase):
    """Build tools can print bytes that aren't valid UTF-8."""

    def test_rebuild_stream_survives_a_bad_byte(self) -> None:
        script = "import sys; sys.stdout.buffer.write(b'a\\n\\xff\\nlast\\n')"
        stream = ComposeBuildStream([sys.executable, "-c", script])
        self.assertEqual(list(stream), ["a", "\ufffd", "last"])
        self.assertEqual(stream.returncode, 0)

    def test_cli_calls_decode_as_utf8_with_replacement(self) -> None:
        client = DockerClient()
        with (
            patch(
                "docksurf_py.core.docker.client.shutil.which",
                return_value="/usr/bin/docker",
            ),
            patch("docksurf_py.core.docker.client.subprocess.run") as run,
        ):
            run.return_value = MagicMock(returncode=0, stdout="{}", stderr="")
            client.container_cp("a", "b")
            client.compose_action("myapp", "stop")
            client.compose_buildable_services("myapp")
        self.assertEqual(run.call_count, 3)
        for call in run.call_args_list:
            self.assertEqual(call.kwargs["encoding"], "utf-8")
            self.assertEqual(call.kwargs["errors"], "replace")


class SubprocessStdinTests(unittest.TestCase):
    """A CLI prompt must get EOF, not fight the TUI for the terminal."""

    def test_cli_calls_close_stdin(self) -> None:
        client = DockerClient()
        with (
            patch(
                "docksurf_py.core.docker.client.shutil.which",
                return_value="/usr/bin/docker",
            ),
            patch("docksurf_py.core.docker.client.subprocess.run") as run,
        ):
            run.return_value = MagicMock(returncode=0, stdout="{}", stderr="")
            client.container_cp("a", "b")
            client.compose_action("myapp", "stop")
            client.compose_buildable_services("myapp")
        self.assertEqual(run.call_count, 3)
        for call in run.call_args_list:
            self.assertEqual(call.kwargs["stdin"], subprocess.DEVNULL)

    def test_rebuild_stream_closes_stdin(self) -> None:
        stream = ComposeBuildStream([sys.executable, "-c", "pass"])
        with patch(
            "docksurf_py.core.docker.streams.subprocess.Popen",
            wraps=subprocess.Popen,
        ) as popen:
            list(stream)
        self.assertEqual(popen.call_args.kwargs["stdin"], subprocess.DEVNULL)


class SubprocessTimeoutTests(unittest.TestCase):
    def _run(self, call, **run_kwargs):
        with (
            patch(
                "docksurf_py.core.docker.client.shutil.which",
                return_value="/usr/bin/docker",
            ),
            patch("docksurf_py.core.docker.client.subprocess.run", **run_kwargs) as run,
        ):
            return call(DockerClient()), run

    def test_each_call_has_a_timeout(self) -> None:
        ok = MagicMock(returncode=0, stdout="{}", stderr="")
        for call, expected in (
            (lambda c: c.container_cp("a", "b"), 1800),
            (lambda c: c.compose_action("myapp", "up"), 1800),
            (lambda c: c.compose_action("myapp", "down"), 600),
            (lambda c: c.compose_buildable_services("myapp"), 60),
        ):
            _, run = self._run(call, return_value=ok)
            self.assertEqual(run.call_args.kwargs["timeout"], expected)

    def test_timeout_is_reported_as_a_failure(self) -> None:
        expired = subprocess.TimeoutExpired(["docker"], 1)
        for call, expected in (
            (lambda c: c.container_cp("a", "b"), "docker cp timed out after 30 min"),
            (
                lambda c: c.compose_action("myapp", "down"),
                "docker compose down timed out after 10 min",
            ),
        ):
            result, _ = self._run(call, side_effect=expired)
            self.assertFalse(result.ok)
            self.assertEqual(result.kind, CommandErrorKind.UNKNOWN)
            self.assertEqual(result.message, expected)


class BuildStreamCleanupTests(unittest.TestCase):
    def test_killed_process_is_reaped(self) -> None:
        stream = ComposeBuildStream(["docker"])
        proc = MagicMock()
        proc.poll.return_value = None
        proc.wait.side_effect = [subprocess.TimeoutExpired(["docker"], 3), -9]
        stream._process = proc
        stream.stop()
        self.assertEqual(
            [c[0] for c in proc.method_calls],
            ["poll", "terminate", "wait", "kill", "wait"],
        )

    def test_abandoned_iteration_closes_stdout(self) -> None:
        script = "import time; print('a', flush=True); time.sleep(30)"
        stream = ComposeBuildStream([sys.executable, "-c", script])
        lines = iter(stream)
        self.assertEqual(next(lines), "a")
        lines.close()
        assert stream._process is not None
        assert stream._process.stdout is not None
        self.assertTrue(stream._process.stdout.closed)
        self.assertIsNotNone(stream._process.returncode)


if __name__ == "__main__":
    unittest.main()
