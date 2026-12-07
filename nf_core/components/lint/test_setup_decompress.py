"""Warn when nf-test setup decompresses test data with a decompress module."""

import re
from pathlib import Path

from nf_core.components.nfcore_component import NFCoreComponent

# Warning, not a failure, until the nf-core/modules nft-utils extract() migration
# pull requests have merged. Promote this to a failure after that.
_LINT_TEST = "test_setup_decompress"
_DECOMPRESS_PROCESSES = ("UNTAR", "UNZIP", "GUNZIP", "XZ_DECOMPRESS")
_DECOMPRESS_MODULES = frozenset({"untar", "unzip", "gunzip", "xz/decompress"})
_RUN_RE = re.compile(r"""run\s*\(\s*["'](UNTAR|UNZIP|GUNZIP|XZ_DECOMPRESS)["']""")
_PROCESS_OUTPUT_RE = re.compile(r"\b[A-Z][A-Z0-9_]*\.out\b")
_URL_RE = re.compile(r"\b(?:https?|ftp)://", re.IGNORECASE)
_TESTDATA_PARAM = "params.modules_testdata_base_path"


def check_test_setup_decompress(component: NFCoreComponent, parent_lint_test: str) -> None:
    """Warn when ``main.nf.test`` decompresses test data with a setup process.

    Matches ``run("UNTAR")`` and ``run ("UNTAR")`` (also ``UNZIP``, ``GUNZIP``,
    and ``XZ_DECOMPRESS``, single or double quotes). The input has to be test
    data: ``params.modules_testdata_base_path`` or an ``http(s)``/``ftp`` URL.

    Skips the decompress modules' own tests, and a run whose block reads another
    setup process's ``.out`` channel.
    """
    test_file = component.main_nf_test
    if test_file is None or not test_file.is_file():
        return

    if _is_decompress_module(component.component_name):
        _passed(component, parent_lint_test, test_file, "Decompress module tests are not checked")
        return

    processes = _processes_decompressing_test_data(test_file.read_text())
    if not processes:
        _passed(
            component,
            parent_lint_test,
            test_file,
            "Test data is not decompressed with " + ", ".join(_DECOMPRESS_PROCESSES),
        )
        return

    for process in processes:
        component.warned.append(
            (
                parent_lint_test,
                _LINT_TEST,
                f"Use nft-utils `extract()` in `setup` instead of `{process}` to decompress test data",
                test_file,
            )
        )


def _passed(component: NFCoreComponent, parent_lint_test: str, test_file: Path, message: str) -> None:
    component.passed.append((parent_lint_test, _LINT_TEST, message, test_file))


def _is_decompress_module(component_name: str) -> bool:
    name = component_name.strip("/").lower()
    return name in _DECOMPRESS_MODULES or any(name.endswith(f"/{module}") for module in _DECOMPRESS_MODULES)


def _processes_decompressing_test_data(content: str) -> list[str]:
    """Return decompress processes whose ``run`` block reads test data."""
    blanked = _blank_comments(content)
    found: list[str] = []
    seen: set[str] = set()
    for match in _RUN_RE.finditer(blanked):
        process = match.group(1)
        block = _brace_block(blanked, match.end())
        if block is None or process in seen or not _block_decompresses_test_data(block):
            continue
        seen.add(process)
        found.append(process)
    return found


def _block_decompresses_test_data(block: str) -> bool:
    """True when the run reads test data and not another setup process's output."""
    if _PROCESS_OUTPUT_RE.search(block):
        return False
    return _TESTDATA_PARAM in block or _URL_RE.search(block) is not None


def _brace_block(content: str, start: int) -> str | None:
    """Return the body of the next ``{...}`` block at or after ``start``."""
    open_at = content.find("{", start)
    if open_at == -1:
        return None
    depth = 1
    i = open_at + 1
    n = len(content)
    while i < n and depth:
        if content.startswith(('"""', "'''"), i):
            quote = content[i : i + 3]
            end = content.find(quote, i + 3)
            if end == -1:
                return None
            i = end + 3
            continue
        char = content[i]
        if char in ("'", '"'):
            quote_end = _end_of_quote(content, i)
            if quote_end is None:
                return None
            i = quote_end
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        i += 1
    if depth != 0:
        return None
    return content[open_at + 1 : i - 1]


def _end_of_quote(content: str, start: int) -> int | None:
    """Return the index just after the closing quote that opens at ``start``."""
    quote = content[start]
    i = start + 1
    n = len(content)
    while i < n:
        if content[i] == "\\":
            i += 2
            continue
        if content[i] == quote:
            return i + 1
        if content[i] == "\n":
            return None
        i += 1
    return None


def _blank_comments(content: str) -> str:
    """Replace ``//`` and ``/* */`` comments with spaces, leaving strings intact."""
    chars = list(content)
    i = 0
    n = len(chars)

    def blank(start: int, end: int) -> None:
        for index in range(start, end):
            if chars[index] != "\n":
                chars[index] = " "

    while i < n:
        if content.startswith(('"""', "'''"), i):
            quote = content[i : i + 3]
            end = content.find(quote, i + 3)
            i = n if end == -1 else end + 3
            continue
        if chars[i] in ("'", '"'):
            quote_end = _end_of_quote(content, i)
            # A quote that never closes (or runs into a newline) is not a string we can skip.
            i = i + 1 if quote_end is None else quote_end
            continue
        if content.startswith("//", i):
            end = content.find("\n", i)
            if end == -1:
                blank(i, n)
                break
            blank(i, end)
            i = end + 1
            continue
        if content.startswith("/*", i):
            end = content.find("*/", i + 2)
            if end == -1:
                blank(i, n)
                break
            blank(i, end + 2)
            i = end + 2
            continue
        i += 1
    return "".join(chars)
