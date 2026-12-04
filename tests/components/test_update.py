"""Unit tests for nf_core/components/update.py"""

from pathlib import Path
from unittest import mock

import pytest

from nf_core.components.constants import NF_CORE_MODULES_REMOTE
from nf_core.components.update import ComponentUpdate

# Fake fork remote and feature branch; ModulesRepo is mocked, so nothing is cloned
FORK_REMOTE_URL = "https://github.com/organization/nf-core-modules.git"
FORK_FEATURE_BRANCH = "feature/my-workflow"


def _make_updater(tmp_path: Path, component_type: str) -> ComponentUpdate:
    """Build a ComponentUpdate on the fork remote/feature branch without cloning anything."""
    updater = object.__new__(ComponentUpdate)
    updater.directory = tmp_path
    updater.component_type = component_type
    updater.branch = FORK_FEATURE_BRANCH
    updater.current_remote = mock.MagicMock(remote_url=FORK_REMOTE_URL, repo_path="my-organization")
    updater.modules_json = mock.MagicMock()
    return updater


def test_get_components_to_update_preserves_upstream_branch_for_subworkflow(tmp_path: Path) -> None:
    updater = _make_updater(tmp_path, component_type="subworkflows")
    updater.modules_json.get_installed_by_entries.return_value = ["subworkflows"]
    updater.modules_json.get_modules_json.return_value = {
        "repos": {
            FORK_REMOTE_URL: {
                "subworkflows": {
                    "my-organization": {
                        "my_subworkflow": {"branch": FORK_FEATURE_BRANCH, "installed_by": ["subworkflows"]},
                    }
                },
                "modules": {
                    "my-organization": {
                        "mymodule/command1": {"branch": FORK_FEATURE_BRANCH, "installed_by": ["my_subworkflow"]},
                    }
                },
            },
            NF_CORE_MODULES_REMOTE: {
                "modules": {
                    "nf-core": {
                        "fastqc": {"branch": "master", "installed_by": ["my_subworkflow"]},
                    }
                }
            },
        }
    }

    modules_to_update, subworkflows_to_update = updater.get_components_to_update("my_subworkflow")

    assert subworkflows_to_update == []
    by_name = {m["name"]: m for m in modules_to_update}
    assert by_name["fastqc"]["git_remote"] == NF_CORE_MODULES_REMOTE
    assert by_name["fastqc"].get("branch") == "master"
    assert by_name["mymodule/command1"]["git_remote"] == FORK_REMOTE_URL
    assert "branch" not in by_name["mymodule/command1"]


def test_get_components_to_update_preserves_other_remote_branch_for_module(tmp_path: Path) -> None:
    updater = _make_updater(tmp_path, component_type="modules")
    updater.modules_json.get_installed_by_entries.return_value = ["upstream_sw"]
    updater.modules_json.get_modules_json.return_value = {
        "repos": {
            NF_CORE_MODULES_REMOTE: {
                "subworkflows": {
                    "nf-core": {
                        "upstream_sw": {"branch": "master", "installed_by": ["subworkflows"]},
                    }
                }
            }
        }
    }

    _, subworkflows_to_update = updater.get_components_to_update("mymodule/command1")

    assert subworkflows_to_update == [{"name": "upstream_sw", "git_remote": NF_CORE_MODULES_REMOTE, "branch": "master"}]


@pytest.mark.parametrize(
    ("component_dict", "expected_branch"),
    [
        ({"name": "fastqc", "git_remote": NF_CORE_MODULES_REMOTE}, None),
        ({"name": "mymodule/command1", "git_remote": FORK_REMOTE_URL}, FORK_FEATURE_BRANCH),
    ],
)
def test_update_dict_component_branch_selection(
    tmp_path: Path, component_dict: dict[str, str], expected_branch: str | None
) -> None:
    """update() picks the ModulesRepo of a linked component via get_linked_component_branch."""
    updater = _make_updater(tmp_path, component_type="modules")

    # Stop update() at its first call after the ModulesRepo has been picked
    class _StopAfterInitError(Exception):
        pass

    with (
        mock.patch("nf_core.components.update.ModulesRepo") as mock_repo,
        mock.patch("nf_core.utils.load_tools_config", side_effect=_StopAfterInitError),
        pytest.raises(_StopAfterInitError),
    ):
        updater.update(component_dict, silent=True)

    mock_repo.assert_called_once_with(component_dict["git_remote"], expected_branch)


def test_manage_changes_in_linked_components_only_applies_branch_to_same_remote(tmp_path: Path) -> None:
    updater = _make_updater(tmp_path, component_type="subworkflows")
    included_modules = [
        {"name": "fastqc", "git_remote": NF_CORE_MODULES_REMOTE},
        {"name": "mymodule/command1"},
    ]

    with (
        mock.patch("nf_core.components.update.get_components_to_install", return_value=(included_modules, [])),
        mock.patch("nf_core.components.update.ComponentInstall") as mock_install_cls,
    ):
        updater.manage_changes_in_linked_components("my_subworkflow", [], [])

    installed_args = [call.args[0] for call in mock_install_cls.return_value.install.call_args_list]
    by_name = {m["name"]: m for m in installed_args}
    assert by_name["fastqc"]["git_remote"] == NF_CORE_MODULES_REMOTE
    assert by_name["fastqc"]["branch"] is None
    assert by_name["mymodule/command1"]["git_remote"] == FORK_REMOTE_URL
    assert by_name["mymodule/command1"]["branch"] == FORK_FEATURE_BRANCH
