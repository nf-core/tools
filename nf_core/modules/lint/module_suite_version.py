"""Check pinned tool versions across related submodules."""

from pathlib import Path

from ruamel.yaml.error import YAMLError

from nf_core.components.components_utils import yaml


def _tool_version(environment: Path, tool: str) -> str | None:
    try:
        with environment.open() as handle:
            data = yaml.load(handle)
    except (OSError, YAMLError):
        return None
    if not isinstance(data, dict):
        return None
    dependencies = data.get("dependencies")
    if not isinstance(dependencies, list):
        return None
    for dep in dependencies:
        if isinstance(dep, str):
            name, separator, version = dep.rsplit("::", 1)[-1].partition("=")
            if name == tool and separator and version:
                return version.split("=", 1)[0]
    return None


def module_suite_version(lint, module):
    """Warn when submodules in the same suite pin different tool versions.

    A suite consists of modules under the same tool directory. The check only
    compares a Conda dependency with the same name as that directory.
    """
    tool = module.component_name.split("/", 1)[0]
    if module.environment_yml is None or (version := _tool_version(module.environment_yml, tool)) is None:
        return

    differing = []
    for other in lint.all_remote_components:
        if (
            other is module
            or other.org != module.org
            or other.component_name.split("/", 1)[0] != tool
            or other.environment_yml is None
        ):
            continue
        if (pin := _tool_version(other.environment_yml, tool)) is not None and pin != version:
            differing.append(f"{other.component_name} ({pin})")

    if differing:
        others = ", ".join(sorted(differing))
        module.warned.append(
            (
                "module_suite_version",
                "module_suite_version",
                f"{module.component_name} pins {tool} {version}; other modules in this suite pin different versions: {others}",
                module.environment_yml,
            )
        )
