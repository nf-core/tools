from types import SimpleNamespace

import pytest

from nf_core.pipelines.lint.subworkflow_versions import subworkflow_versions


@pytest.mark.parametrize(
    ("location", "include"),
    [
        ("main.nf", "./subworkflows/local/qc"),
        ("workflows/pipeline.nf", "../subworkflows/nf-core/qc"),
        ("subworkflows/local/qc/main.nf", "../filter"),
    ],
)
def test_warns_for_pipelines_and_subworkflows(tmp_path, location, include):
    workflow = tmp_path / location
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow.write_text(
        f"""include {{
        QC as QC_ALIAS
        }} from '{include}'
        include {{ FASTP }} from '../modules/nf-core/fastp'
        workflow {{
            // QC_ALIAS.out.versions.first()
            /* QC_ALIAS.out.versions.first() */
            main:
            FASTP.out.versions.first()
            emit:
            versions = QC_ALIAS.out.versions.first()
        }}
        """
    )
    result = subworkflow_versions(SimpleNamespace(wf_path=tmp_path))
    assert len(result["warned"]) == 1
    assert location in result["warned"][0]
    assert "QC_ALIAS" in result["warned"][0]
    workflow.write_text(workflow.read_text().replace("versions = QC_ALIAS.out.versions.first()", "versions = QC_ALIAS.out.versions"))
    assert not subworkflow_versions(SimpleNamespace(wf_path=tmp_path))["warned"]
