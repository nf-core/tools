"""Check pinned versions and tool metadata across related submodules."""

import json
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
            if name == tool and separator:
                return version.removeprefix("=").split("=", 1)[0] or None
    return None


def _tool_entries(module) -> list[str] | None:
    try:
        metadata = module.load_meta_yml()
    except (OSError, YAMLError):
        return None
    tools = metadata.get("tools") if isinstance(metadata, dict) else None
    if not isinstance(tools, list):
        return None
    # Declaration order does not change which tools and attributes are recorded.
    return sorted(json.dumps(tool, sort_keys=True, default=str) for tool in tools)


def module_suite_version(lint, module):
    """Check versions and metadata within a suite of modules.

    A suite consists of modules under the same tool directory in the same
    organization.

    module_suite_version
    ^^^^^^^^^^^^^^^^^^^^

    Warn when two submodules pin different versions of the Conda package with
    the same name as the tool directory.

    module_suite_tools
    ^^^^^^^^^^^^^^^^^^

    Warn when two submodules have different ``tools`` entries in ``meta.yml``.
    """
    tool = module.component_name.split("/", 1)[0]
    siblings = [
        other
        for other in lint.all_remote_components
        if other is not module and other.org == module.org and other.component_name.split("/", 1)[0] == tool
    ]
    if not siblings:
        return

    version = _tool_version(module.environment_yml, tool) if module.environment_yml is not None else None
    tools = _tool_entries(module)

    differing_versions = []
    differing_metadata = []
    for other in siblings:
        if version is not None and other.environment_yml is not None:
            pin = _tool_version(other.environment_yml, tool)
            if pin is not None and pin != version:
                differing_versions.append(f"{other.component_name} ({pin})")
        if tools is not None:
            entries = _tool_entries(other)
            if entries is not None and entries != tools:
                differing_metadata.append(other.component_name)

    if differing_versions:
        others = ", ".join(sorted(differing_versions))
        module.warned.append(
            (
                "module_suite_version",
                "module_suite_version",
                f"{module.component_name} pins {tool} {version}; other modules in this suite pin different versions: {others}",
                module.environment_yml,
            )
        )
    if differing_metadata:
        others = ", ".join(sorted(differing_metadata))
        module.warned.append(
            (
                "module_suite_version",
                "module_suite_tools",
                f"{module.component_name} has different meta.yml tools entries from: {others}",
                module.meta_yml,
            )
        )
