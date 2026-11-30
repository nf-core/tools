"""Tests for nf_core.nextflow.nf_structure."""

from unittest import mock

from nf_core.nextflow.nf_ast import NextflowSource
from nf_core.nextflow.nf_structure import Declaration, Element, Emit, Include, Param

from .test_nf_ast_matching import needs_parser

SAMPLE = """\
include { FOO; BAR as BAZ } from '../foo/main'
params.input = null
params { outdir: String = 'results' }

process TOOL {
    tag "$meta.id"
    label 'process_low'
    label 'process_long'

    input:
    tuple val(meta), path(reads, stageAs: 'r/*')
    path fasta

    output:
    tuple val(meta), path("*.bam"), emit: bam, optional: true
    tuple val("${task.process}"), val('tool'), eval('tool --version'), topic: versions, emit: versions_tool
    stdout emit: log

    shell:
    '''
    tool !{reads} > out.bam
    '''

    stub:
    "touch out.bam"
}

workflow SUB {
    take:
    ch_in // reads
    main:
    FOO(ch_in)
    emit:
    bam = FOO.out.bam
    ch_in
}
"""


@needs_parser
def test_processes():
    [process] = NextflowSource(SAMPLE).processes() or []
    assert (process.name, process.line, process.body, process.stub, process.template) == (
        "TOOL",
        5,
        "shell",
        True,
        None,
    )
    assert process.directives == {"tag": ('"$meta.id"',), "label": ("'process_low'", "'process_long'")}
    assert process.inputs == (
        Declaration("tuple", (Element("val", "meta"), Element("path", "reads", {"stageAs": "'r/*'"})), {}, line=11),
        Declaration("path", (Element("path", "fasta"),), {}, line=12),
    )
    bam, versions, log = process.outputs
    assert (bam.emit, bam.optional, [e.value for e in bam.elements]) == ("bam", True, ["meta", '"*.bam"'])
    assert (versions.emit, versions.topic) == ("versions_tool", "versions")
    assert [e.qualifier for e in versions.elements] == ["val", "val", "eval"]
    assert (log.qualifier, log.emit, log.elements) == ("stdout", "log", (Element("stdout", ""),))


@needs_parser
def test_workflows_includes_params():
    src = NextflowSource(SAMPLE)
    [workflow] = src.workflows() or []
    assert (workflow.name, workflow.takes) == ("SUB", ("ch_in",))
    assert workflow.emits == (Emit("bam", "FOO.out.bam"), Emit("ch_in", None))
    assert src.includes() == [Include("FOO", None, "../foo/main", 1), Include("BAR", "BAZ", "../foo/main", 1)]
    assert src.params() == [Param("input", "null", None, 2), Param("outdir", "'results'", "String", 3)]


def _extract_all(src):
    return src.processes(), src.workflows(), src.includes(), src.params()


def test_extractors_none_without_structural_parse():
    assert _extract_all(NextflowSource("workflow { foo(1 }")) == (None,) * 4  # MISSING ')', or no parser
    with mock.patch("nf_core.nextflow.nf_ast.parser_available", return_value=False):
        assert _extract_all(NextflowSource(SAMPLE)) == (None,) * 4
