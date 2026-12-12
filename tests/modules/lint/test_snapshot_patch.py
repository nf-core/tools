import json
import shutil
from pathlib import Path

import git
import pytest
from click.testing import CliRunner

from nf_core.__main__ import nf_core_cli
from nf_core.components.components_differ import ComponentsDiffer


@pytest.mark.parametrize("snapshot_patch", [False, True])
def test_modules_lint_reads_main_nf_after_snapshot_patch(tmp_path, monkeypatch, snapshot_patch):
    """A valid patch to a test snapshot must not replace main.nf during linting."""
    module_path = Path("modules/nf-core/example")
    remote = tmp_path / "remote"
    remote_module = remote / module_path
    (remote_module / "tests").mkdir(parents=True)
    (remote / ".nf-core.yml").write_text("repository_type: modules\norg_path: nf-core\n")
    (remote_module / "main.nf").write_text(
        "process EXAMPLE {\n"
        "    label 'process_single'\n"
        "    container \"${ workflow.containerEngine == 'singularity' ?\n"
        "        'https://depot.galaxyproject.org/singularity/example:1.0' :\n"
        "        'quay.io/biocontainers/example:1.0' }\"\n"
        "    output:\n"
        "    val 1, emit: value\n"
        "    when:\n"
        "    task.ext.when == null || task.ext.when\n"
        "    script:\n"
        "    'echo example'\n"
        "}\n"
    )
    snapshot = Path("tests/main.nf.test.snap")
    (remote_module / snapshot).write_text('{"value": 1}')
    repository = git.Repo.init(remote, initial_branch="main")
    repository.git.add(A=True)
    actor = git.Actor("Test", "test@example.invalid")
    commit = repository.index.commit("Add example module", author=actor, committer=actor)

    remote_url = f"https://example.invalid/nf-core/snapshot-patch-{snapshot_patch}.git"
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{remote.as_uri()}.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", remote_url)

    pipeline = tmp_path / "pipeline"
    pipeline.mkdir()
    (pipeline / ".nf-core.yml").write_text("repository_type: pipeline\n")
    (pipeline / "nextflow.config").write_text("manifest.name = 'example'\n")
    installed_module = pipeline / module_path
    shutil.copytree(remote_module, installed_module)
    modules_json = {
        "name": "example",
        "homePage": "",
        "repos": {
            remote_url: {
                "modules": {
                    "nf-core": {"example": {"branch": "main", "git_sha": commit.hexsha, "installed_by": ["modules"]}}
                }
            }
        },
    }
    (pipeline / "modules.json").write_text(json.dumps(modules_json))
    if snapshot_patch:
        (installed_module / snapshot).write_text('{"value": 2}')
        ComponentsDiffer.write_diff_file(
            installed_module / "example.diff",
            "example",
            "nf-core",
            remote_module,
            installed_module,
            for_git=False,
            dsp_from_dir=module_path,
            dsp_to_dir=module_path,
        )

    monkeypatch.chdir(pipeline)
    result = CliRunner().invoke(
        nf_core_cli,
        ["modules", "-g", remote_url, "-b", "main", "--no-pull", "lint", "example", "-k", "main_nf", "--plain-text"],
    )
    assert result.exit_code == 0, result.output
