"""Execute Nextflow commands and interpret their captured output."""

import json
import logging
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from nf_core.errors import CommandError

log = logging.getLogger(__name__)


class NextflowError(CommandError):
    """Nextflow exited with a nonzero status."""


class NextflowLaunchError(RuntimeError):
    """The OS could not start Nextflow for a reason other than a missing executable."""


@dataclass(frozen=True)
class NextflowRun:
    command: str
    returncode: int
    stdout: bytes
    stderr: bytes

    def check(self) -> "NextflowRun":
        if self.returncode:
            raise NextflowError(self.command, self.returncode, self.stdout, self.stderr)
        return self

    def json(self) -> Any:
        """Read the JSON payload, allowing Nextflow status lines around it."""
        text = self.stdout.decode("utf-8")
        start = re.search(r"^[ \t]*(?=\{)", text, re.MULTILINE)
        if start is None:
            return json.loads(text)
        parsed, _ = json.JSONDecoder().raw_decode(text, start.end())
        return parsed


def _run(args: Sequence[str], *, command: str | None = None) -> NextflowRun:
    argv = ["nextflow", *args]
    if command is None:
        command = " ".join(argv)
    log.debug(f"Running command: {command}")
    try:
        proc = subprocess.run(argv, capture_output=True, check=False)
    except FileNotFoundError as e:
        raise RuntimeError(
            "It looks like nextflow is not installed. Please ensure it is available in your PATH."
        ) from e
    except OSError as e:
        raise NextflowLaunchError(str(e)) from e
    return NextflowRun(command, proc.returncode, proc.stdout, proc.stderr)


def run(args: Sequence[str]) -> NextflowRun:
    return _run(args).check()


def run_interactive(command: str) -> None:
    """Run the shell command with inherited stdin, stdout, and stderr."""
    subprocess.call(command, shell=True)


def inspect(path: Path, profile: str | None = None, params_file: Path | None = None) -> NextflowRun:
    profile_args = ["-profile", profile] if profile else []
    args = ["inspect", "-format", "json", *profile_args]
    # Preserve the download diagnostic, including quotes around a retry params file.
    command = f"nextflow inspect -format json {' '.join(profile_args)}"
    if params_file is not None:
        args.extend(["-params-file", str(params_file)])
        command += f' -params-file "{params_file}"'
    return _run([*args, str(path)], command=f"{command} {path}").check()


def config(path: Path) -> NextflowRun:
    return run(["config", "-o", "json", str(path)])


def lint(paths: Sequence[str | Path]) -> NextflowRun:
    """Lint all paths in one invocation. Read findings with ``json()`` even on a nonzero exit."""
    return _run(["lint", "-o", "json", *map(str, paths)])


# This is the minimal version of Nextflow required to fetch containers with `nextflow inspect`
NF_INSPECT_MIN_NF_VERSION = (25, 4, 4, False)

# This is the maximal version of nf-core/tools that does not require `nextflow inspect` for downloads
NFCORE_VER_LAST_WITHOUT_NF_INSPECT = (3, 3, 2)


# Pretty print a Nextflow version tuple
def pretty_nf_version(version: tuple[int, int, int, bool]) -> str:
    return f"{version[0]}.{version[1]:02}.{version[2]}" + ("-edge" if version[3] else "")


@lru_cache(maxsize=1)
def version() -> tuple[int, int, int, bool] | None:
    """Get the version of Nextflow installed on the system. Cached for the lifetime of the process."""
    try:
        result = run(["-v"])
    except NextflowLaunchError as e:
        raise RuntimeError("Failed to run Nextflow version check.") from e

    try:
        version_string = result.stdout.decode("utf-8").strip().split()[-1]
        number, separator, _ = version_string.partition("-")
        parts = number.split(".")
        return int(parts[0]), int(parts[1]), int(parts[2]), bool(separator)
    except (IndexError, ValueError) as e:
        log.warning(f"Error getting Nextflow version: {e}")
        return None


# Check that the Nextflow version >= the minimal version required
# This is used to ensure that we can run `nextflow inspect`
def check_nextflow_version(minimal_nf_version: tuple[int, int, int, bool], silent=False) -> bool:
    """Check the version of Nextflow installed on the system.

    Args:
        minimal_nf_version (tuple[int, int, int, bool]): The minimal version of Nextflow required.
        silent (bool): Whether to log the version or not.
    Returns:
        bool: True if the installed version is greater than or equal to `minimal_nf_version`
    """
    nf_version = version()
    if nf_version is None:
        return False

    parsed_version_str = pretty_nf_version(nf_version)

    if silent:
        log.debug(f"Detected Nextflow version {parsed_version_str}")
    else:
        log.info(f"Detected Nextflow version {parsed_version_str}")

    return nf_version >= minimal_nf_version
