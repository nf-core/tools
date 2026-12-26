import json
import logging
import posixpath
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from nf_core.utils import get_wf_files

log = logging.getLogger(__name__)

PIPELINE_SCHEMA = "nextflow_schema.json"
# Schemas that aren't the pipeline's own: installed nf-core components, and tests
EXCLUDED_DIRS = (("modules",), ("subworkflows", "nf-core"), ("tests",))


def _find_schema_references(node: Any, name: str = "") -> Iterator[tuple[str, str]]:
    """Yield ``(name, path)`` for each ``schema`` keyword in a JSON schema.

    ``name`` is the key of the object that holds the keyword, i.e. the parameter or field name.
    A parameter that is itself called ``schema`` holds an object, so only string values count.
    """
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "schema" and isinstance(value, str):
                yield name, value
            else:
                yield from _find_schema_references(value, key)
    elif isinstance(node, list):
        for value in node:
            yield from _find_schema_references(value, name)


def _resolve_reference(wf_path: Path, schema_file: str, ref: str) -> str | None:
    """Return the pipeline-relative path that a ``schema`` link points to, or ``None`` if there is no file.

    Like nf-schema, look next to the schema that holds the link first, then from the pipeline root.
    """
    for candidate in (posixpath.join(posixpath.dirname(schema_file), ref), ref):
        candidate = posixpath.normpath(candidate)
        if (wf_path / candidate).is_file():
            return candidate
    return None


def _is_json_schema(path: Path) -> bool:
    """Whether a file is a JSON schema, i.e. its ``$schema`` is a JSON Schema meta-schema.

    Other JSON files can name the schema they follow in ``$schema``, e.g. ``.devcontainer/devcontainer.json``.
    """
    try:
        data = json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and "json-schema.org" in str(data.get("$schema", ""))


def schema_references(self) -> dict[str, list[str]]:
    """Check that the pipeline's JSON schemas are linked from ``nextflow_schema.json``, with valid paths.

    nf-schema only validates the file given to a parameter, such as a sample sheet,
    when the parameter links to a JSON schema with the ``schema`` keyword in ``nextflow_schema.json``.
    Other tools that read the pipeline schema, such as Seqera Platform, find these schemas the same way.

    Links are followed from ``nextflow_schema.json`` and from the schemas it links to.
    A JSON schema is a JSON file whose ``$schema`` is a JSON Schema meta-schema (``json-schema.org``).
    Schemas in ``modules/``, ``subworkflows/nf-core/`` and ``tests/`` are not checked.

    * Failure: If a JSON schema in the pipeline is not linked with ``schema``.
      Link it from the parameter it validates, or delete it if the pipeline doesn't use it.
    * Failure: If a ``schema`` path is absolute. Paths are relative to the pipeline root:
      nf-schema 3.1.0 and later look for an absolute path such as ``/assets/schema_input.json``
      at the root of the filesystem.
    * Failure: If a ``schema`` path points to a file that doesn't exist.

    Some schemas can't be linked, for example when the pipeline chooses one of several schemas
    for a parameter at runtime. List these in ``.nf-core.yml``:

    .. code-block:: yaml

        lint:
          schema_references:
            - assets/schema_input_genome.json
            - assets/schema_input_reads.json
    """
    passed: list[str] = []
    failed: list[str] = []
    ignored: list[str] = []

    wf_path = Path(self.wf_path)
    if not (wf_path / PIPELINE_SCHEMA).is_file():
        ignored.append(f"`{PIPELINE_SCHEMA}` not found")
        return {"passed": passed, "failed": failed, "ignored": ignored}

    config = self.lint_config.get("schema_references", []) if self.lint_config is not None else []
    ignore_files = {posixpath.normpath(f) for f in config} if isinstance(config, list) else set()

    # Follow the `schema` links from the pipeline schema, then from each schema it links to
    linked: set[str] = set()
    checked: set[str] = set()
    parse_failed = False
    to_check = [PIPELINE_SCHEMA]
    while to_check:
        schema_file = to_check.pop()
        if schema_file in checked:
            continue
        checked.add(schema_file)
        try:
            schema = json.loads((wf_path / schema_file).read_text())
        except json.JSONDecodeError as e:
            failed.append(f"Could not parse `{schema_file}`: {e}")
            parse_failed = True
            continue

        for name, ref in _find_schema_references(schema):
            is_absolute = ref.startswith("/") or Path(ref).is_absolute()
            if is_absolute:
                failed.append(
                    f"`{name}` in `{schema_file}` links to a schema with an absolute path: `{ref}`. "
                    f"Use a path relative to the pipeline root, e.g. `{ref.lstrip('/')}`"
                )
            # Follow an absolute link too, so that its schema isn't reported again as unlinked
            target = _resolve_reference(wf_path, schema_file, ref.lstrip("/"))
            if target is None:
                if not is_absolute:
                    failed.append(f"`{name}` in `{schema_file}` links to a schema that doesn't exist: `{ref}`")
                continue
            linked.add(target)
            to_check.append(target)
            if not is_absolute:
                passed.append(f"`{name}` in `{schema_file}` links to `{target}`")

    # Without every link, the schemas it links to would be reported as unlinked
    if parse_failed:
        return {"passed": passed, "failed": failed, "ignored": ignored}

    for path in sorted(get_wf_files(wf_path)):
        rel_path = path.relative_to(wf_path)
        file = rel_path.as_posix()
        if (
            path.suffix != ".json"
            or file == PIPELINE_SCHEMA
            or file in linked
            or any(rel_path.parts[: len(d)] == d for d in EXCLUDED_DIRS)
            or not _is_json_schema(path)
        ):
            continue
        if file in ignore_files:
            ignored.append(f"`{file}` is not linked from `{PIPELINE_SCHEMA}`")
        else:
            failed.append(
                f"`{file}` is not linked from `{PIPELINE_SCHEMA}`. "
                f'Add `"schema": "{file}"` to the parameter it validates, or delete it if the pipeline doesn\'t use it. '
                "If it can't be linked, e.g. because the schema is chosen at runtime, "
                "list it under `schema_references` in the `lint` section of `.nf-core.yml`"
            )

    return {"passed": passed, "failed": failed, "ignored": ignored}
