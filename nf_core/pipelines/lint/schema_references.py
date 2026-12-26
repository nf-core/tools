import json
import logging
import posixpath
from collections.abc import Iterator
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SAMPLESHEET_SCHEMA = "assets/schema_input.json"


def _find_schema_references(node: Any, name: str = "") -> Iterator[tuple[str, str]]:
    """Yield ``(name, path)`` for each ``schema`` keyword in a JSON schema.

    ``name`` is the key of the object that holds the keyword, i.e. the parameter name.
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


def schema_references(self) -> dict[str, list[str]]:
    """Check that the ``schema`` links in ``nextflow_schema.json`` are valid, and that the sample sheet schema is linked.

    nf-schema only validates the file given to a parameter, such as a sample sheet,
    when the parameter links to a JSON schema with the ``schema`` keyword in ``nextflow_schema.json``.
    Other tools that read the pipeline schema, such as Seqera Platform, find sample sheet schemas the same way.

    * Failure: If ``assets/schema_input.json`` exists, but no parameter links to it with ``schema``.
      Link it from the parameter that takes the sample sheet, or delete it if the pipeline doesn't use it.
    * Failure: If a ``schema`` path is absolute. Paths are relative to the pipeline root:
      nf-schema 3.1.0 and later look for an absolute path such as ``/assets/schema_input.json``
      at the root of the filesystem.
    * Failure: If a ``schema`` path points to a file that doesn't exist.
    """
    passed: list[str] = []
    failed: list[str] = []
    ignored: list[str] = []

    wf_path = Path(self.wf_path)
    schema_file = wf_path / "nextflow_schema.json"
    if not schema_file.is_file():
        ignored.append("`nextflow_schema.json` not found")
        return {"passed": passed, "failed": failed, "ignored": ignored}

    try:
        schema = json.loads(schema_file.read_text())
    except json.JSONDecodeError as e:
        failed.append(f"Could not parse `nextflow_schema.json`: {e}")
        return {"passed": passed, "failed": failed, "ignored": ignored}

    linked = set()
    for param, ref in _find_schema_references(schema):
        relative_ref = ref.lstrip("/")
        # Count an absolute link as linked, so that it fails once, below, and not again as unlinked
        linked.add(posixpath.normpath(relative_ref))
        if ref.startswith("/") or Path(ref).is_absolute():
            failed.append(
                f"Parameter `{param}` links to a schema with an absolute path: `{ref}`. "
                f"Use a path relative to the pipeline root, e.g. `{relative_ref}`"
            )
        elif not (wf_path / ref).is_file():
            failed.append(f"Parameter `{param}` links to a schema that doesn't exist: `{ref}`")
        else:
            passed.append(f"Parameter `{param}` links to `{ref}`")

    if (wf_path / SAMPLESHEET_SCHEMA).is_file():
        if posixpath.normpath(SAMPLESHEET_SCHEMA) in linked:
            passed.append(f"`{SAMPLESHEET_SCHEMA}` is linked from `nextflow_schema.json`")
        else:
            failed.append(
                f"`{SAMPLESHEET_SCHEMA}` is not linked from any parameter in `nextflow_schema.json`. "
                f'Add `"schema": "{SAMPLESHEET_SCHEMA}"` to the parameter that takes the sample sheet, '
                "or delete the file if the pipeline doesn't use it"
            )

    return {"passed": passed, "failed": failed, "ignored": ignored}
