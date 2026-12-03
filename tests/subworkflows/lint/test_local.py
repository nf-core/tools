import shutil
from pathlib import Path

import nf_core.subworkflows

from ...test_subworkflows import TestSubworkflows


class TestSubworkflowsLintLocal(TestSubworkflows):
    """Test linting local subworkflows"""

    def setUp(self) -> None:
        super().setUp()
        assert self.subworkflow_install.install("fastq_align_bowtie2")
        self.install_path = Path(self.pipeline_dir, "subworkflows", "nf-core", "fastq_align_bowtie2")
        self.local_path = Path(self.pipeline_dir, "subworkflows", "local", "fastq_align_bowtie2")

    def test_subworkflows_lint_local(self):
        shutil.move(self.install_path, self.local_path)
        subworkflow_lint = nf_core.subworkflows.SubworkflowLint(directory=self.pipeline_dir)
        subworkflow_lint.lint(print_results=False, local=True)
        assert len(subworkflow_lint.failed) == 0, f"Linting failed with {[x.__dict__ for x in subworkflow_lint.failed]}"
        assert len(subworkflow_lint.passed) > 0
        assert len(subworkflow_lint.warned) >= 0

    def test_subworkflows_lint_local_missing_files(self):
        shutil.move(self.install_path, self.local_path)
        Path(self.local_path, "meta.yml").unlink()
        subworkflow_lint = nf_core.subworkflows.SubworkflowLint(directory=self.pipeline_dir)
        subworkflow_lint.lint(print_results=False, local=True)
        assert len(subworkflow_lint.failed) == 0, f"Linting failed with {[x.__dict__ for x in subworkflow_lint.failed]}"
        assert len(subworkflow_lint.passed) > 0
        assert len(subworkflow_lint.warned) >= 0
        warnings = [x.message for x in subworkflow_lint.warned]
        assert "Subworkflow `meta.yml` does not exist" in warnings

    def test_subworkflows_lint_local_old_format(self):
        Path(self.pipeline_dir, "subworkflows", "local").mkdir(exist_ok=True)
        local = Path(self.pipeline_dir, "subworkflows", "local", "fastq_align_bowtie2.nf")
        shutil.copy(Path(self.install_path, "main.nf"), local)
        self.subworkflow_remove.remove("fastq_align_bowtie2", force=True)
        subworkflow_lint = nf_core.subworkflows.SubworkflowLint(directory=self.pipeline_dir)
        subworkflow_lint.lint(print_results=False, local=True)
        assert len(subworkflow_lint.failed) == 0, f"Linting failed with {[x.__dict__ for x in subworkflow_lint.failed]}"
        assert len(subworkflow_lint.passed) > 0
        assert len(subworkflow_lint.warned) >= 0


def test_generated_helper_has_no_unused_imports_or_todos(tmp_path):
    from itertools import product
    from types import SimpleNamespace

    from jinja2 import Environment, PackageLoader

    from nf_core.components.nfcore_component import NFCoreComponent
    from nf_core.subworkflows.lint.main_nf import main_nf
    from nf_core.subworkflows.lint.subworkflow_todos import subworkflow_todos

    template = Environment(loader=PackageLoader("nf_core", "pipeline-template")).get_template(
        "subworkflows/local/utils_nfcore_pipeline_pipeline/main.nf"
    )
    component_dir = tmp_path / "subworkflows" / "local" / "utils_nfcore_sample_pipeline"
    component_dir.mkdir(parents=True)
    for email, nf_schema in product((False, True), repeat=2):
        workflow = component_dir / "main.nf"
        workflow.write_text(
            template.render(
                name="nf-core/sample",
                email=email,
                nf_schema=nf_schema,
                citations=True,
                multiqc=True,
                fastqc=True,
                igenomes=False,
                is_nfcore=True,
                default_branch="main",
            )
        )
        subworkflow = SimpleNamespace(
            main_nf=workflow,
            component_dir=component_dir,
            parse_include_statement=NFCoreComponent.parse_include_statement,
            passed=[],
            warned=[],
            failed=[],
        )
        main_nf(None, subworkflow)
        subworkflow_todos(None, subworkflow)
        assert not subworkflow.failed
        assert not subworkflow.warned
