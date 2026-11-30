"""Structural (AST-based) matching of Nextflow code via ast-grep.

Uses the tree-sitter-nextflow grammar (https://github.com/nextflow-io/tree-sitter-nextflow)
registered as an ast-grep custom language. The compiled parser library is taken from:

1. The ``NFCORE_TREE_SITTER_NEXTFLOW_LIB`` environment variable (path to a locally
   built ``libnextflow.so`` / ``libnextflow.dylib``, e.g. to test grammar changes), or
2. The installed ``tree-sitter-nextflow`` package (its compiled binding
   exports the ``tree_sitter_nextflow`` symbol ast-grep needs).

If neither is available, :func:`parser_available` returns ``False`` and callers
should fall back to text-based matching.

Usage::

    src = NextflowSource.from_file(path)  # or NextflowSource(text); parsed at most once
    for rule in rules:
        for match in src.find(rule):  # structural, or the rule's regex if the tree is unusable
            print(match.line, match.text, match.captures)
"""

import ctypes
import logging
import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cache, cached_property, lru_cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from ast_grep_py import SgNode
    from tree_sitter import Parser

    from nf_core.nextflow import nf_structure

log = logging.getLogger(__name__)

#: File extensions handed to the Nextflow grammar. Groovy files with class
#: definitions usually fail to parse and fall back to regex matching.
NEXTFLOW_EXTENSIONS = {".nf", ".config", ".groovy"}


def _find_library() -> Path | None:
    """Locate the compiled tree-sitter-nextflow parser library."""
    env_path = os.environ.get("NFCORE_TREE_SITTER_NEXTFLOW_LIB")
    if env_path:
        if Path(env_path).is_file():
            return Path(env_path)
        log.debug(f"NFCORE_TREE_SITTER_NEXTFLOW_LIB set but not a file: {env_path}")

    try:
        import tree_sitter_nextflow
    except ImportError:
        return None
    return next(Path(tree_sitter_nextflow.__file__).parent.glob("_binding*"), None)


@cache
def parser_available() -> bool:
    """Register the Nextflow custom language with ast-grep (once per process).

    Returns False if ast-grep-py or the compiled parser library is unavailable.
    """
    try:
        from ast_grep_py import register_dynamic_language
    except ImportError:
        log.info("ast-grep-py not installed: Nextflow lint checks fall back to regex matching")
        return False

    lib = _find_library()
    if lib is None:
        log.info("tree-sitter-nextflow not installed: Nextflow lint checks fall back to regex matching")
        return False

    try:
        register_dynamic_language(
            {
                "nextflow": {
                    "library_path": str(lib),
                    "language_symbol": "tree_sitter_nextflow",
                    "expando_char": "_",
                    # required at runtime but missing from the CustomLang type stub
                    "extensions": ["nf", "config"],  # type: ignore[typeddict-unknown-key]
                }
            }
        )
    except RuntimeError as e:
        # e.g. an outdated library that does not export the parser symbol
        log.debug(f"Could not register Nextflow ast-grep language from {lib}: {e}")
        return False
    try:
        grammar_version = version("tree-sitter-nextflow")
    except PackageNotFoundError:
        grammar_version = "unknown"
    log.debug(f"Registered Nextflow ast-grep language from {lib} (tree-sitter-nextflow {grammar_version})")
    return True


def _language_from_library(lib: Path) -> object:
    """PyCapsule for the ``tree_sitter_nextflow`` symbol of a compiled parser library."""
    symbol = ctypes.cdll.LoadLibrary(str(lib)).tree_sitter_nextflow
    symbol.restype = ctypes.c_void_p
    capsule_new = ctypes.pythonapi.PyCapsule_New
    capsule_new.restype = ctypes.py_object
    capsule_new.argtypes = (ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p)
    return capsule_new(symbol(), b"tree_sitter.Language", None)


@cache
def _error_checker() -> "Parser | None":
    """py-tree-sitter parser, used only for ``has_error`` (ast-grep-py cannot see MISSING nodes).

    Uses the same parser library as the registered ast-grep language.
    """
    lib = _find_library()
    if lib is None:
        return None
    try:
        import tree_sitter_nextflow
        from tree_sitter import Language, Parser

        if lib.parent == Path(tree_sitter_nextflow.__file__).parent:
            return Parser(Language(tree_sitter_nextflow.language()))
        return Parser(Language(_language_from_library(lib)))
    except (ImportError, OSError, AttributeError, ValueError) as e:
        log.debug(f"Could not load {lib} for parse-error checks, checking ERROR nodes only: {e}")
        return None


def has_parse_errors(source: str, root: "SgNode | None" = None) -> bool:
    """True if ``source`` does not parse cleanly (ERROR *or* MISSING nodes).

    Falls back to an ERROR-node search on ``root`` if py-tree-sitter is not installed.
    """
    parser = _error_checker()
    if parser is not None:
        return parser.parse(source.encode("utf-8")).root_node.has_error
    if root is None:
        from ast_grep_py import SgRoot

        root = SgRoot(source, "nextflow").root()
    return root.find(kind="ERROR") is not None


@cache
def load_rule(path: Path) -> dict:
    """Load and validate an ast-grep lint rule file (id, severity, message, rule, ...)."""
    with open(path) as fh:
        rule = yaml.safe_load(fh)
    missing = {"id", "language", "message", "rule"} - set(rule or {})
    if missing:
        raise ValueError(f"ast-grep rule {path} is missing required keys: {', '.join(sorted(missing))}")
    if rule["language"] != "nextflow":
        raise ValueError(f"ast-grep rule {path} must set `language: nextflow`, not {rule['language']!r}")
    return rule


#: Keys of a rule file that ast-grep's ``find_all(config=...)`` understands
_RULE_CONFIG_KEYS = ("rule", "constraints", "utils")


def _rule_config(rule_config: dict) -> dict:
    return {key: rule_config[key] for key in _RULE_CONFIG_KEYS if key in rule_config}


def scan(source: str, rule_config: dict):
    """Find all nodes matching a full ast-grep rule config (rule/constraints/utils)."""
    from ast_grep_py import SgRoot

    return SgRoot(source, "nextflow").root().find_all(config=_rule_config(rule_config))


#: Rule ids that failed to compile against the installed grammar (warned once, then regex only)
_INVALID_RULES: set[str] = set()

#: ``$NAME`` (single node) and ``$$$NAME`` (list of nodes) metavariables in ast-grep patterns
_METAVARIABLE_RE = re.compile(r"\$(\$\$)?([A-Z_][A-Z0-9_]*)")


@dataclass(frozen=True)
class Match:
    """A rule match: 1-based start line, matched text and metavariable captures (structural matches only)."""

    line: int
    text: str
    captures: dict[str, str | list[str]] = field(default_factory=dict)


def _metavariables(rule_config: object) -> set[tuple[str, bool]]:
    """``(name, is_multi)`` for every metavariable in the patterns of a rule config."""
    found: set[tuple[str, bool]] = set()
    if isinstance(rule_config, dict):
        for key, value in rule_config.items():
            if key == "pattern" and isinstance(value, str):
                found.update((name, bool(multi)) for multi, name in _METAVARIABLE_RE.findall(value))
            elif key == "pattern" and isinstance(value, dict) and isinstance(value.get("context"), str):
                found.update((name, bool(multi)) for multi, name in _METAVARIABLE_RE.findall(value["context"]))
            else:
                found |= _metavariables(value)
    elif isinstance(rule_config, list):
        for item in rule_config:
            found |= _metavariables(item)
    return found


def _regex_matches(rule_config: dict, text: str) -> Iterator[Match]:
    """Line-by-line matches of the rule's optional ``metadata.fallback-regex``."""
    fallback = (rule_config.get("metadata") or {}).get("fallback-regex")
    if not fallback:
        return
    pattern = re.compile(fallback)
    for line_number, line in enumerate(text.splitlines(), start=1):
        if pattern.search(line):
            yield Match(line_number, line.strip())


class NextflowSource:
    """Nextflow code held in memory, parsed lazily and at most once.

    Use :meth:`find` / :meth:`matches` to run any number of rules against it. Matching is
    structural when the parser is available and the source parses cleanly (no ERROR or
    MISSING nodes), otherwise each rule's optional ``metadata.fallback-regex`` is used.
    """

    def __init__(self, text: str, path: Path | None = None, *, parse: bool = True):
        """``parse=False`` never builds a tree (for non-Nextflow files): rules use their regex."""
        self.text = text
        self.path = path
        self.parse = parse

    @classmethod
    def from_file(cls, path: Path) -> "NextflowSource":
        """Load a file, reusing the same object until the file changes. Raises ``OSError``."""
        stat = path.stat()
        return _load_source(path, stat.st_mtime_ns, stat.st_size)

    @property
    def label(self) -> str:
        return str(self.path) if self.path is not None else "<string>"

    @cached_property
    def root(self) -> "SgNode | None":
        """ast-grep tree, or ``None`` if not parsed (``parse=False`` or parser not installed)."""
        if not self.parse or not parser_available():
            return None
        from ast_grep_py import SgRoot

        return SgRoot(self.text, "nextflow").root()

    @cached_property
    def has_errors(self) -> bool:
        """True if the tree contains ERROR or MISSING nodes."""
        errors = self.root is not None and has_parse_errors(self.text, self.root)
        if errors:
            log.debug(f"{self.label} has parse errors, rules fall back to regex matching")
        return errors

    @property
    def structural(self) -> bool:
        """True if structural matching can be trusted for this source."""
        return self.root is not None and not self.has_errors

    def find(self, rule_config: dict) -> Iterator[Match]:
        """All matches of a rule: structural if possible, else the rule's fallback regex."""
        rule_id = str(rule_config.get("id"))
        if self.structural and rule_id not in _INVALID_RULES:
            assert self.root is not None
            try:
                nodes = self.root.find_all(config=_rule_config(rule_config))
            except RuntimeError as e:
                # e.g. the rule uses a node kind the installed grammar does not have
                _INVALID_RULES.add(rule_id)
                reason = str(e).splitlines()[0]
                log.warning(f"ast-grep rule {rule_id!r} is invalid for this grammar ({reason}), using regex")
            else:
                metavariables = _metavariables(_rule_config(rule_config))
                for node in nodes:
                    captures: dict[str, str | list[str]] = {}
                    for name, multi in metavariables:
                        if multi:
                            captures[name] = [n.text() for n in node.get_multiple_matches(name) if n.is_named()]
                        elif (captured := node.get_match(name)) is not None:
                            captures[name] = captured.text()
                    yield Match(node.range().start.line + 1, node.text(), captures)
                return
        yield from _regex_matches(rule_config, self.text)

    def matches(self, rule_config: dict) -> bool:
        """True if the rule matches anywhere in the source."""
        return next(self.find(rule_config), None) is not None

    # Structure extraction, see nf_core.nextflow.nf_structure. Each returns None if not structural.

    def processes(self) -> "list[nf_structure.Process] | None":
        from nf_core.nextflow import nf_structure

        return nf_structure.processes(self)

    def workflows(self) -> "list[nf_structure.Workflow] | None":
        from nf_core.nextflow import nf_structure

        return nf_structure.workflows(self)

    def includes(self) -> "list[nf_structure.Include] | None":
        from nf_core.nextflow import nf_structure

        return nf_structure.includes(self)

    def params(self) -> "list[nf_structure.Param] | None":
        from nf_core.nextflow import nf_structure

        return nf_structure.params(self)


@lru_cache(maxsize=256)
def _load_source(path: Path, mtime_ns: int, size: int) -> NextflowSource:
    """Cached by path, mtime and size so a lint run parses each file once."""
    text = path.read_text(encoding="utf-8", errors="replace")
    return NextflowSource(text, path, parse=path.suffix in NEXTFLOW_EXTENSIONS)


def find_matches(rule_config: dict, files: Iterable[Path], regex_unparseable: bool = False):
    """Yield ``(file, line_number, snippet)`` for every rule match across files.

    Prefer :class:`NextflowSource` in new code. Each Nextflow/Groovy file is matched
    via :meth:`NextflowSource.find` (structural, or the rule's optional
    ``metadata.fallback-regex`` if the parser is missing, the file has parse errors or the
    rule is invalid for the installed grammar).

    Files with other extensions (e.g. markdown, yaml) are skipped unless
    ``regex_unparseable`` is True (for rules that target all file types, like
    TODOs); this is the same whether or not the parser is installed.
    """
    for file in files:
        if file.suffix not in NEXTFLOW_EXTENSIONS and not regex_unparseable:
            continue
        try:
            source = NextflowSource.from_file(file)
        except (FileNotFoundError, IsADirectoryError, PermissionError) as e:
            log.debug(f"Could not open file {file} while scanning for {rule_config.get('id')}: {e}")
            continue
        for match in source.find(rule_config):
            yield file, match.line, match.text
