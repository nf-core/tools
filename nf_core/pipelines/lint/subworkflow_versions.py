from pathlib import Path

from nf_core.components.subworkflow_versions import truncated_subworkflow_versions


def subworkflow_versions(self) -> dict[str, list[str]]:
    """Warn when a workflow uses only the first version from an included subworkflow."""
    root = Path(self.wf_path)
    paths = [root / "main.nf", *(root / "workflows").rglob("*.nf"), *(root / "subworkflows").rglob("*.nf")]
    warned = []
    for path in sorted(paths):
        if path.is_file():
            relative = path.relative_to(root)
            for name in truncated_subworkflow_versions(
                path.read_text(), in_subworkflow=relative.parts[0] == "subworkflows"
            ):
                warned.append(f"`{relative}` uses only the first version from `{name}`; use its full versions channel.")
    return {"warned": warned}
