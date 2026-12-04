"""Regression tests for Nextflow subprocess output and caller-specific failure handling."""

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from nf_core import nextflow
from nf_core.components.nfcore_component import NFCoreComponent
from nf_core.pipelines import list as pipeline_list
from nf_core.utils import fetch_wf_config

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "nextflow-inspect.json").read_text())


@pytest.mark.parametrize(
    "capture", FIXTURE["captures"], ids=lambda c: f"{c['version']}-{c['workflow']}-agent-{c['agent_mode']}"
)
def test_inspect_captured_streams(capture):
    args = FIXTURE["command"]
    child = subprocess.CompletedProcess(
        args, capture["returncode"], capture["stdout"].encode(), capture["stderr"].encode()
    )
    with patch("subprocess.run", return_value=child) as invoke:
        result = nextflow._run(args[1:])
    invoke.assert_called_once_with(args, capture_output=True, check=False)
    if capture["workflow"] == "good":
        assert result.check().json() == {"processes": [{"name": "HELLO", "container": "alpine:3"}]}
    else:
        with pytest.raises(nextflow.NextflowError) as exc:
            result.check()
        assert exc.value.returncode == 1
        assert (exc.value.stdout, exc.value.stderr) == (child.stdout, child.stderr)
        assert "Invalid process directive" in exc.value.output
        assert "Script compilation failed" in exc.value.output


def test_status_url_before_json():
    result = nextflow.NextflowRun("nextflow config", 0, b'Monitor using this URL: https://x\n{"params": {}}', b"")
    assert result.json() == {"params": {}}


def test_inspect_agent_mode_json_with_brace_in_workdir():
    stdout = (
        b"[PIPELINE] {x}main.nf | profile=standard\n"
        b"[WORKDIR] /tmp/run{batch}/work\n"
        b'{"processes": [{"name": "HELLO", "container": "alpine:3"}]}\n'
        b"[SUCCESS] completed=0 failed=0 cached=0\n"
    )
    result = nextflow.NextflowRun("nextflow inspect -format json main.nf", 0, stdout, b"")
    assert result.json() == {"processes": [{"name": "HELLO", "container": "alpine:3"}]}


def test_inspect_passes_paths_as_single_arguments(tmp_path):
    path = tmp_path / "pipeline dir/main.nf"
    params = tmp_path / "test params.yml"
    with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, b"{}", b"")) as invoke:
        nextflow.inspect(path, "docker,test", params)
    invoke.assert_called_once_with(
        ["nextflow", "inspect", "-format", "json", "-profile", "docker,test", "-params-file", str(params), str(path)],
        capture_output=True,
        check=False,
    )


def test_lint_preserves_json_findings_on_nonzero_exit():
    paths = [Path("first file.nf"), Path("second file.nf")]
    args = ["nextflow", "lint", "-o", "json", "first file.nf", "second file.nf"]
    findings = {"errors": [{"filename": str(path), "message": "Invalid process directive"} for path in paths]}
    child = subprocess.CompletedProcess(args, 1, json.dumps(findings).encode(), b"")
    with patch("subprocess.run", return_value=child) as invoke:
        result = nextflow.lint(paths)

    invoke.assert_called_once_with(args, capture_output=True, check=False)
    assert result.returncode == 1
    assert result.json() == findings


def test_os_launch_error_fallbacks(tmp_path, monkeypatch):
    monkeypatch.setenv("NXF_HOME", str(tmp_path))
    monkeypatch.setenv("NXF_ASSETS", str(tmp_path / "absent"))
    (tmp_path / "main.nf").write_text("params.example = true\n")
    with patch("subprocess.run", side_effect=PermissionError()):
        assert fetch_wf_config(tmp_path) == {"params": {"example": None}}
        workflows = pipeline_list.Workflows()
        workflows.get_local_nf_workflows()
        assert workflows.local_workflows == []
        assert pipeline_list.get_local_wf("nf-core/example") is None
        with pytest.raises(RuntimeError, match="Failed to run Nextflow version check"):
            nextflow.version.__wrapped__()


def test_config_cache_and_missing_executable(tmp_path, monkeypatch):
    monkeypatch.setenv("NXF_HOME", str(tmp_path))
    (tmp_path / "nextflow.config").write_text("params.a = 1\n")
    with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, b'{"params":{"a":1}}', b"")):
        assert fetch_wf_config(tmp_path) == {"params": {"a": 1}}
    with patch("subprocess.run", side_effect=FileNotFoundError()):
        assert fetch_wf_config(tmp_path) == {"params": {"a": 1}}
        with pytest.raises(UserWarning, match="Please ensure it is available in your PATH"):
            fetch_wf_config(tmp_path, cache_config=False)


@pytest.mark.parametrize("status,stdout", [(1, b"details"), (0, b"malformed")])
def test_component_inspect_fallback(tmp_path, status, stdout):
    (tmp_path / "main.nf").write_text("process EXAMPLE {}\n")
    component = NFCoreComponent("example", None, tmp_path, "pipeline", tmp_path, "modules", remote_component=False)
    with (
        patch.object(nextflow, "check_nextflow_version", return_value=True),
        patch("subprocess.run", return_value=subprocess.CompletedProcess([], status, stdout, b"")),
    ):
        assert component.get_container_with_inspect("singularity") is None


@pytest.mark.parametrize(
    "output,expected",
    [
        (b"nextflow version 25.10.4", (25, 10, 4, False)),
        (b"nextflow version 26.05.0-edge", (26, 5, 0, True)),
        (b"invalid", None),
    ],
)
def test_version(output, expected):
    with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, output, b"")):
        assert nextflow.version.__wrapped__() == expected


def test_retry_command_diagnostic(tmp_path):
    params = tmp_path / "test params.yml"
    child = subprocess.CompletedProcess([], 3, b"details", b"summary")
    with patch("subprocess.run", return_value=child), pytest.raises(nextflow.NextflowError) as exc:
        nextflow.inspect(Path("main.nf"), "docker", params)
    assert str(exc.value) == (
        f"""Command 'nextflow inspect -format json -profile docker -params-file "{params}" main.nf' failed with exit code 3"""
        "\ndetails\nsummary"
    )
