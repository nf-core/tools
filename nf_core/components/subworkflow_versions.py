"""Detect truncation of version channels from included subworkflows."""

import re
from pathlib import PurePosixPath

_TOKENS = re.compile(r"""(?:/\*[\s\S]*?\*/|//[^\n]*)|("[^"\\]*(?:\\.[^"\\]*)*"|'[^'\\]*(?:\\.[^'\\]*)*')""")
_INCLUDES = re.compile(r"""^\s*include\s*\{([^}]*)\}\s*from\s*['"]([^'"]+)['"]""", re.MULTILINE)


def truncated_subworkflow_versions(source: str, *, in_subworkflow: bool = False) -> list[str]:
    """Return subworkflow names or aliases whose versions stream uses first()."""
    without_comments = _TOKENS.sub(lambda token: token[1] if token[1] else "\n" * token[0].count("\n") or " ", source)
    included = set()
    for symbols, link in _INCLUDES.findall(without_comments):
        parts = PurePosixPath(link).parts
        if "modules" in parts or not ("subworkflows" in parts or (in_subworkflow and link.startswith("../"))):
            continue
        for symbol in symbols.split(";"):
            name = symbol.split()
            if name:
                included.add(name[-1])
    code = _TOKENS.sub(" ", without_comments)
    return [
        name
        for name in sorted(included)
        if re.search(rf"\b{re.escape(name)}\s*\.\s*out\s*\.\s*versions\s*\.\s*first\s*\(", code)
    ]
