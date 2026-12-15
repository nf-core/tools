"""Unit tests for nf_core/components/install.py"""

from unittest import mock

import pytest

from nf_core.components.constants import NF_CORE_MODULES_REMOTE
from nf_core.components.install import ComponentInstall

# Fake fork remote and feature branch; ModulesRepo is mocked, so nothing is cloned
FORK_REMOTE_URL = "https://github.com/organization/nf-core-modules.git"
FORK_FEATURE_BRANCH = "feature/my-workflow"


@pytest.mark.parametrize(
    ("component_dict", "expected_branch"),
    [
        ({"name": "fastqc", "git_remote": NF_CORE_MODULES_REMOTE}, None),
        ({"name": "mymodule/command1", "git_remote": FORK_REMOTE_URL}, FORK_FEATURE_BRANCH),
    ],
)
def test_install_dict_component_branch_selection(component_dict: dict[str, str], expected_branch: str | None) -> None:
    """install() picks the ModulesRepo of a linked component via get_linked_component_branch."""
    # Bare ComponentInstall on the fork; repo_type "modules" makes install() return right after picking the repo
    installer = object.__new__(ComponentInstall)
    installer.branch = FORK_FEATURE_BRANCH
    installer.sha = None
    installer.current_remote = mock.MagicMock(remote_url=FORK_REMOTE_URL)
    installer.repo_type = "modules"

    with mock.patch("nf_core.components.install.ModulesRepo") as mock_repo:
        assert installer.install(component_dict, silent=True) is False

    mock_repo.assert_called_once_with(component_dict["git_remote"], expected_branch)
