import json
import posixpath
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import jsonschema

from nf_core.utils import get_wf_files

PIPELINE_SCHEMA = "nextflow_schema.json"
EXCLUDED_DIRS = ("modules/", "subworkflows/nf-core/")

# Meta-schema that gives one error per `schema` link; `$dynamicAnchor` makes it apply to nested schemas
_LINK_FINDER = jsonschema.Draft202012Validator(
    {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://nf-co.re/schema_links",
        "$dynamicAnchor": "meta",
        "$ref": "https://json-schema.org/draft/2020-12/schema",
        "properties": {"schema": {"not": {"type": "string"}}},
    }
)


def _find_schema_references(schema: Any) -> Iterator[tuple[str, str]]:
    """Yield ``(parameter name, path)`` for each ``schema`` keyword in a JSON schema."""
    for error in _LINK_FINDER.iter_errors(schema):
        path = list(error.absolute_path)
        if error.validator == "not" and path[-1:] == ["schema"]:
            yield str(path[-2]) if len(path) > 1 else "", error.instance


def _resolve_reference(wf_path: Path, schema_file: str, ref: str) -> str | None:
    """Resolve a link like nf-schema: next to the schema that holds it, then from the pipeline root."""
    for candidate in (posixpath.join(posixpath.dirname(schema_file), ref), ref):
        candidate = posixpath.normpath(candidate)
        if (wf_path / candidate).is_file():
            return candidate
    return None


def _is_json_schema(path: Path) -> bool:
    """Check for a JSON Schema meta-schema, as other JSON files can also have a ``$schema`` key."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and "json-schema.org" in str(data.get("$schema", ""))


def schema_references(self) -> dict[str, list[str]]:
    """Check that the pipeline's JSON schemas are linked from ``nextflow_schema.json``, with valid paths.

    nf-schema only validates the file given to a parameter, such as a sample sheet,
    when the parameter links to a JSON schema with the ``schema`` keyword in ``nextflow_schema.json``.
    Other tools that read the pipeline schema, such as Seqera Platform, find these schemas the same way.

    Links are followed from ``nextflow_schema.json`` and from the schemas it links to.
    A JSON schema is a JSON file whose ``$schema`` is a JSON Schema meta-schema (``json-schema.org``).
    Schemas in ``modules/``, ``subworkflows/nf-core/`` and any ``tests/`` directory are not checked.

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

    linked = {PIPELINE_SCHEMA}
    parse_failed = False
    to_check = [PIPELINE_SCHEMA]
    while to_check:
        schema_file = to_check.pop()
        try:
            schema = json.loads((wf_path / schema_file).read_text())
        except (OSError, ValueError) as e:
            failed.append(f"Could not parse `{schema_file}`: {e}")
            parse_failed = True
            continue

        for name, ref in _find_schema_references(schema):
            target = _resolve_reference(wf_path, schema_file, ref.lstrip("/"))
            if ref.startswith("/"):
                failed.append(
                    f"`{name}` in `{schema_file}` links to a schema with an absolute path: `{ref}`. "
                    f"Use a path relative to the pipeline root, e.g. `{ref.lstrip('/')}`"
                )
            elif target is None:
                failed.append(f"`{name}` in `{schema_file}` links to a schema that doesn't exist: `{ref}`")
            else:
                passed.append(f"`{name}` in `{schema_file}` links to `{target}`")
            # Also for absolute links, so they aren't reported again as unlinked
            if target is not None and target not in linked:
                linked.add(target)
                to_check.append(target)

    # Links are incomplete, so unlinked schemas can't be determined
    if parse_failed:
        return {"passed": passed, "failed": failed, "ignored": ignored}

    for path in sorted(get_wf_files(wf_path)):
        rel_path = path.relative_to(wf_path)
        file = rel_path.as_posix()
        if (
            path.suffix != ".json"
            or file in linked
            or file.startswith(EXCLUDED_DIRS)
            or "tests" in rel_path.parts[:-1]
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
