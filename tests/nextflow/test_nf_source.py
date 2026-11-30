"""Tests for nf_core.nextflow.nf_ast.NextflowSource."""

from unittest import mock

from nf_core.nextflow import nf_ast
from nf_core.nextflow.nf_ast import Match, NextflowSource

from .test_nf_ast_matching import SYSTEM_EXIT_RULE, TODO_RULE, _write, needs_parser

EXIT_SOURCE = 'workflow {\n  log.info "System.exit(1)"\n  System.exit(0)\n  System.exit(1)\n}\n'


@needs_parser
def test_find_in_memory_structural():
    src = NextflowSource(EXIT_SOURCE)
    assert src.structural
    assert list(src.find(SYSTEM_EXIT_RULE)) == [Match(4, "System.exit(1)", {"CODE": "1"})]
    assert src.matches(SYSTEM_EXIT_RULE)


@needs_parser
def test_parse_once_for_many_rules():
    src = NextflowSource(EXIT_SOURCE)
    with mock.patch("nf_core.nextflow.nf_ast.has_parse_errors", wraps=nf_ast.has_parse_errors) as checked:
        root = src.root
        for rule in (SYSTEM_EXIT_RULE, TODO_RULE, dict(SYSTEM_EXIT_RULE, id="test_system_exit_2")):
            list(src.find(rule))
    assert checked.call_count == 1
    assert src.root is root


def test_from_file_cached_until_modified(tmp_path):
    nf = _write(tmp_path, "main.nf", EXIT_SOURCE)
    first = NextflowSource.from_file(nf)
    assert NextflowSource.from_file(nf) is first
    nf.write_text(EXIT_SOURCE + "// changed\n")  # new size, so a new cache key
    assert NextflowSource.from_file(nf) is not first


def test_not_structural_uses_regex():
    with mock.patch("nf_core.nextflow.nf_ast.parser_available", return_value=False):
        src = NextflowSource(EXIT_SOURCE)
        assert not src.structural
        # the regex cannot tell a string from code, and has no captures
        assert list(src.find(SYSTEM_EXIT_RULE)) == [Match(2, 'log.info "System.exit(1)"'), Match(4, "System.exit(1)")]


def test_parse_false_uses_regex():
    src = NextflowSource("<!-- TODO nf-core: fill in -->\n", parse=False)
    assert src.root is None
    assert [m.line for m in src.find(TODO_RULE)] == [1]


def _rule(rule):
    return {"id": "test_rule", "language": "nextflow", "message": "m", "rule": rule}


@needs_parser
def test_multi_capture_named_nodes_only():
    [match] = NextflowSource("x = foo(1, 2)").find(_rule({"pattern": "foo($$$ARGS)"}))
    assert match.captures == {"ARGS": ["1", "2"]}


@needs_parser
def test_pattern_object_captures():
    rule = _rule({"pattern": {"context": "foo($A)", "selector": "call_expression"}})
    [match] = NextflowSource("x = foo(1)").find(rule)
    assert match.captures == {"A": "1"}


@needs_parser
def test_error_checker_uses_env_library(tmp_path, monkeypatch):
    import shutil
    from pathlib import Path

    import tree_sitter_nextflow

    package_lib = next(Path(tree_sitter_nextflow.__file__).parent.glob("_binding*"))
    lib = tmp_path / "libnextflow.so"
    shutil.copy(package_lib, lib)
    monkeypatch.setenv("NFCORE_TREE_SITTER_NEXTFLOW_LIB", str(lib))
    nf_ast._error_checker.cache_clear()
    try:
        assert nf_ast._error_checker() is not None
        assert nf_ast.has_parse_errors("workflow { foo(1 }") is True  # MISSING ')'
        assert nf_ast.has_parse_errors("workflow { foo(1) }") is False
    finally:
        nf_ast._error_checker.cache_clear()
