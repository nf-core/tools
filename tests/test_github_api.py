"""Tests for the GitHub API session authentication setup."""

import logging

import pytest
import yaml

from nf_core.github_api import GitHubAPISession

MISSING_TOKEN_WARNING = "Could not find GitHub authentication token"


@pytest.fixture
def session(tmp_path, monkeypatch):
    """A session with no GitHub CLI config and no GITHUB_TOKEN."""
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    gh_session = GitHubAPISession()
    gh_session.auth = None
    return gh_session


def missing_token_warnings(caplog):
    return [r.getMessage() for r in caplog.records if MISSING_TOKEN_WARNING in r.getMessage()]


def test_missing_token_warning_says_how_to_fix(session, caplog):
    with caplog.at_level(logging.WARNING, logger="nf_core.github_api"):
        session.setup_github_auth()

    assert session.auth is None
    warnings = missing_token_warnings(caplog)
    assert len(warnings) == 1
    assert "gh auth login" in warnings[0]
    assert "GITHUB_TOKEN" in warnings[0]


def test_no_missing_token_warning_with_gh_cli_config(session, tmp_path, caplog):
    gh_config_dir = tmp_path / ".config" / "gh"
    gh_config_dir.mkdir(parents=True)
    (gh_config_dir / "hosts.yml").write_text(
        yaml.safe_dump({"github.com": {"user": "octocat", "oauth_token": "dummy-token"}})
    )

    with caplog.at_level(logging.WARNING, logger="nf_core.github_api"):
        session.setup_github_auth()

    assert session.auth_mode == "gh CLI config: octocat"
    assert missing_token_warnings(caplog) == []


def test_no_missing_token_warning_with_github_token(session, monkeypatch, caplog):
    monkeypatch.setenv("GITHUB_TOKEN", "dummy-token")

    with caplog.at_level(logging.WARNING, logger="nf_core.github_api"):
        session.setup_github_auth()

    assert session.auth_mode == "Bearer token with GITHUB_TOKEN"
    assert missing_token_warnings(caplog) == []
