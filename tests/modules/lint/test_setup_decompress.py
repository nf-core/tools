"""Warn when nf-test setup decompresses test data with UNTAR/UNZIP/GUNZIP/XZ_DECOMPRESS."""

from pathlib import Path

from nf_core.components.nfcore_component import NFCoreComponent
from nf_core.modules.lint.module_tests import module_tests
from nf_core.subworkflows.lint.subworkflow_tests import subworkflow_tests

_LINT_TEST = "test_setup_decompress"


def _message(process: str) -> str:
    return f"Use nft-utils `extract()` in `setup` instead of `{process}` to decompress test data"


def _make_component(tmp_path: Path, name: str, body: str, component_type: str = "modules") -> NFCoreComponent:
    parts = name.split("/")
    root = "modules" if component_type == "modules" else "subworkflows"
    component_dir = tmp_path.joinpath(root, "nf-core", *parts)
    component_dir.mkdir(parents=True)
    (component_dir / "main.nf").write_text('process FOO {\n    script:\n    """\n    echo hi\n    """\n}\n')
    tests = component_dir / "tests"
    tests.mkdir()
    (tests / "main.nf.test").write_text(body)
    return NFCoreComponent(name, None, component_dir, "modules", tmp_path, component_type)


def _wrap(setup: str) -> str:
    return f"""\
nextflow_process {{

    name "Test Process EXAMPLE"
    script "../main.nf"
    process "EXAMPLE"

{setup}
}}
"""


def _lint(component: NFCoreComponent, component_type: str = "modules") -> None:
    if component_type == "modules":
        module_tests(None, component)
    else:
        subworkflow_tests(None, component)


def _results(component: NFCoreComponent, bucket: str) -> list[tuple[str, str, str, Path]]:
    return [item for item in getattr(component, bucket) if item[1] == _LINT_TEST]


def test_warns_when_untar_reads_modules_testdata(tmp_path: Path):
    """run("UNTAR") of params.modules_testdata_base_path is a warning, not a failure."""
    body = _wrap(
        """\
    setup {
        run("UNTAR") {
            script "../../../untar/main.nf"
            process {
                \"\"\"
                input[0] = [
                    [],
                    file(params.modules_testdata_base_path + 'genomics/sarscov2/genome/db/kraken2.tar.gz', checkIfExists: true)
                ]
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "fastqc", body)
    _lint(component)

    warned = _results(component, "warned")
    assert warned == [("module_tests", _LINT_TEST, _message("UNTAR"), component.main_nf_test)]
    assert _results(component, "failed") == []


def test_warns_when_run_has_a_space_before_the_paren(tmp_path: Path):
    """nf-test files also write run ("UNTAR")."""
    body = _wrap(
        """\
    setup {
        run ("UNTAR") {
            script "../../../untar/main.nf"
            process {
                \"\"\"
                input[0] = file(params.modules_testdata_base_path + 'generic/tar/hello.tar.gz', checkIfExists: true)
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "fastqc", body)
    _lint(component)

    assert _results(component, "warned") == [("module_tests", _LINT_TEST, _message("UNTAR"), component.main_nf_test)]


def test_warns_for_single_quoted_unzip_and_url_inputs(tmp_path: Path):
    """Single quotes and an http(s) URL are test data, same as the modules testdata param."""
    body = _wrap(
        """\
    setup {
        run('UNZIP') {
            script "../../../unzip/main.nf"
            process {
                \"\"\"
                input[0] = [ [], file('https://example.com/data/sample.zip', checkIfExists: true) ]
                \"\"\"
            }
        }
        run("XZ_DECOMPRESS") {
            script "../../../xz/decompress/main.nf"
            process {
                \"\"\"
                input[0] = [ [], file("http://example.com/data/sample.tar.xz", checkIfExists: true) ]
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "fastqc", body)
    _lint(component)

    warned = _results(component, "warned")
    assert [item[2] for item in warned] == [_message("UNZIP"), _message("XZ_DECOMPRESS")]
    assert all(item[0] == "module_tests" and item[3] == component.main_nf_test for item in warned)


def test_skips_decompression_of_another_setup_process_output(tmp_path: Path):
    """GUNZIP of ARIA2.out is not test data, even if a comment still mentions the testdata path."""
    body = _wrap(
        """\
    setup {
        run("ARIA2") {
            script "../../../aria2/main.nf"
            process {
                \"\"\"
                input[0] = [
                    [ id:'test' ],
                    params.modules_testdata_base_path + 'proteomics/interproscan/genomeProperties.txt.gz'
                ]
                \"\"\"
            }
        }
        run("GUNZIP") {
            // previously file(params.modules_testdata_base_path + 'proteomics/interproscan/genomeProperties.txt.gz')
            script "../../../gunzip/main.nf"
            process {
                \"\"\"
                input[0] = ARIA2.out.downloaded_file
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "pygenprop/build", body)
    _lint(component)

    assert _results(component, "warned") == []
    assert _results(component, "failed") == []


def test_skips_mixed_process_output_and_url(tmp_path: Path):
    """A run that consumes another setup process's output is skipped."""
    body = _wrap(
        """\
    setup {
        run("GUNZIP") {
            script "../../../gunzip/main.nf"
            process {
                \"\"\"
                input[0] = ARIA2.out.downloaded_file
                input[1] = file('https://example.com/also.gz', checkIfExists: true)
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "fastqc", body)
    _lint(component)

    assert _results(component, "warned") == []


def test_skips_decompress_modules_own_tests(tmp_path: Path):
    """gunzip and xz/decompress may feed compressed test data to themselves."""
    gunzip_body = _wrap(
        """\
    setup {
        run("GUNZIP") {
            script "../main.nf"
            process {
                \"\"\"
                input[0] = Channel.of([
                    [],
                    file(params.modules_testdata_base_path + 'genomics/sarscov2/illumina/fastq/test_1.fastq.gz', checkIfExists: true)
                ])
                \"\"\"
            }
        }
    }
"""
    )
    gunzip = _make_component(tmp_path, "gunzip", gunzip_body)
    _lint(gunzip)
    assert _results(gunzip, "warned") == []

    xz_body = _wrap(
        """\
    test("archive") {
        setup {
            run("XZ_DECOMPRESS") {
                script "../main.nf"
                process {
                    \"\"\"
                    input[0] = file(params.modules_testdata_base_path + 'generic/xz/hello.tar.xz', checkIfExists: true)
                    \"\"\"
                }
            }
        }
    }
"""
    )
    xz = _make_component(tmp_path / "xzcase", "xz/decompress", xz_body)
    _lint(xz)
    assert _results(xz, "warned") == []


def test_ignores_commented_out_runs_and_other_processes(tmp_path: Path):
    """Commented-out setup runs and non-decompress processes are not test-data decompression."""
    body = _wrap(
        """\
    // run("UNTAR") {
    //     input[0] = file(params.modules_testdata_base_path + 'generic/tar/hello.tar.gz')
    // }
    /* run("UNZIP") {
        input[0] = file('https://example.com/data.zip')
    } */
    setup {
        run("FASTQC") {
            script "../../../fastqc/main.nf"
            process {
                \"\"\"
                input[0] = file(params.modules_testdata_base_path + 'genomics/sarscov2/illumina/fastq/test_1.fastq.gz', checkIfExists: true)
                \"\"\"
            }
        }
        run("UNTAR") {
            script "../../../untar/main.nf"
            process {
                \"\"\"
                input[0] = file('hello.tar.gz', checkIfExists: true)
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "fastqc", body)
    _lint(component)

    assert _results(component, "warned") == []
    assert any(item[1] == _LINT_TEST for item in component.passed)


def test_subworkflow_lint_warns_on_gunzip_testdata(tmp_path: Path):
    """subworkflows lint applies the same warning to main.nf.test."""
    body = _wrap(
        """\
    setup {
        run("GUNZIP") {
            script "../../../modules/nf-core/gunzip/main.nf"
            process {
                \"\"\"
                input[0] = [
                    [ id:'reference' ],
                    file(params.modules_testdata_base_path + "genomics/homo_sapiens/genome/genome.fa.gz", checkIfExists: true)
                ]
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "bam_sort_stats_samtools", body, component_type="subworkflows")
    _lint(component, component_type="subworkflows")

    assert _results(component, "warned") == [
        ("subworkflow_tests", _LINT_TEST, _message("GUNZIP"), component.main_nf_test)
    ]
    assert _results(component, "failed") == []


def test_warns_when_out_is_only_mentioned_in_a_process_script_comment(tmp_path: Path):
    """A // comment inside the process script that mentions .out does not hide test data."""
    body = _wrap(
        """\
    setup {
        run("UNTAR") {
            script "../../../untar/main.nf"
            process {
                \"\"\"
                // previously input[0] = ARIA2.out.downloaded_file
                input[0] = file(params.modules_testdata_base_path + 'generic/tar/hello.tar.gz', checkIfExists: true)
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "fastqc", body)
    _lint(component)

    assert _results(component, "warned") == [("module_tests", _LINT_TEST, _message("UNTAR"), component.main_nf_test)]
    assert _results(component, "failed") == []


def test_ignores_commented_testdata_line_when_input_is_process_output(tmp_path: Path):
    """A commented-out modules_testdata_base_path line does not warn when the input is ARIA2.out.x."""
    body = _wrap(
        """\
    setup {
        run("GUNZIP") {
            script "../../../gunzip/main.nf"
            process {
                \"\"\"
                // input[0] = file(params.modules_testdata_base_path + 'generic/gz/hello.gz', checkIfExists: true)
                input[0] = ARIA2.out.x
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "fastqc", body)
    _lint(component)

    assert _results(component, "warned") == []
    assert _results(component, "failed") == []


def test_warns_for_run_with_alias(tmp_path: Path):
    """run("GUNZIP", alias: ...) of test data is still a warning."""
    body = _wrap(
        """\
    setup {
        run("GUNZIP", alias: "GUNZIP_REF") {
            script "../../../gunzip/main.nf"
            process {
                \"\"\"
                input[0] = file(params.modules_testdata_base_path + 'genomics/homo_sapiens/genome/genome.fa.gz', checkIfExists: true)
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "fastqc", body)
    _lint(component)

    assert _results(component, "warned") == [("module_tests", _LINT_TEST, _message("GUNZIP"), component.main_nf_test)]


def test_warns_once_per_decompress_process(tmp_path: Path):
    """Each decompress process is reported once when setup runs it more than once."""
    body = _wrap(
        """\
    setup {
        run("UNTAR") {
            script "../../../untar/main.nf"
            process {
                \"\"\"
                input[0] = file(params.modules_testdata_base_path + 'generic/tar/one.tar.gz', checkIfExists: true)
                \"\"\"
            }
        }
        run("GUNZIP") {
            script "../../../gunzip/main.nf"
            process {
                \"\"\"
                input[0] = file(params.modules_testdata_base_path + 'genomics/homo_sapiens/genome/genome.fa.gz', checkIfExists: true)
                \"\"\"
            }
        }
        run("UNTAR") {
            script "../../../untar/main.nf"
            process {
                \"\"\"
                input[0] = file(params.modules_testdata_base_path + 'generic/tar/two.tar.gz', checkIfExists: true)
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "fastqc", body)
    _lint(component)

    warned = _results(component, "warned")
    assert [item[2] for item in warned] == [_message("UNTAR"), _message("GUNZIP")]
    assert _results(component, "failed") == []


def test_warns_when_component_name_only_ends_with_a_decompress_module(tmp_path: Path):
    """foo/untar only ends with the untar module name, so setup UNTAR of test data still warns."""
    body = _wrap(
        """\
    setup {
        run("UNTAR") {
            script "../../../untar/main.nf"
            process {
                \"\"\"
                input[0] = file(params.modules_testdata_base_path + 'generic/tar/hello.tar.gz', checkIfExists: true)
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "foo/untar", body)
    _lint(component)

    assert _results(component, "warned") == [("module_tests", _LINT_TEST, _message("UNTAR"), component.main_nf_test)]
    assert _results(component, "failed") == []


def test_ignores_dryrun_of_untar(tmp_path: Path):
    """dryrun("UNTAR") is not run("UNTAR"), so it does not warn."""
    body = _wrap(
        """\
    setup {
        dryrun("UNTAR") {
            script "../../../untar/main.nf"
            process {
                \"\"\"
                input[0] = file(params.modules_testdata_base_path + 'generic/tar/hello.tar.gz', checkIfExists: true)
                \"\"\"
            }
        }
    }
"""
    )
    component = _make_component(tmp_path, "fastqc", body)
    _lint(component)

    assert _results(component, "warned") == []
    assert _results(component, "failed") == []
    assert any(item[1] == _LINT_TEST for item in component.passed)
