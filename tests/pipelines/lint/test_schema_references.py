import json

import nf_core.pipelines.lint

from ..test_lint import TestLint


class TestLintSchemaReferences(TestLint):
    def setUp(self) -> None:
        super().setUp()
        self.new_pipeline = self._make_pipeline_copy()
        self.schema_path = self.new_pipeline / "nextflow_schema.json"
        self.schema = json.loads(self.schema_path.read_text())

    def _input_param(self) -> dict:
        return self.schema["$defs"]["input_output_options"]["properties"]["input"]

    def _lint(self) -> dict[str, list[str]]:
        self.schema_path.write_text(json.dumps(self.schema, indent=4))
        lint_obj = nf_core.pipelines.lint.PipelineLint(self.new_pipeline)
        return lint_obj.schema_references()

    def test_template_passes(self):
        result = self._lint()
        assert result["failed"] == []
        assert "`assets/schema_input.json` is linked from `nextflow_schema.json`" in result["passed"]

    def test_unlinked_samplesheet_schema(self):
        del self._input_param()["schema"]
        result = self._lint()
        assert len(result["failed"]) == 1
        assert "`assets/schema_input.json` is not linked" in result["failed"][0]

    def test_unlinked_but_no_samplesheet_schema(self):
        del self._input_param()["schema"]
        (self.new_pipeline / "assets" / "schema_input.json").unlink()
        result = self._lint()
        assert result["failed"] == []

    def test_absolute_path(self):
        self._input_param()["schema"] = "/assets/schema_input.json"
        result = self._lint()
        # Fails once for the absolute path, not again as unlinked
        assert len(result["failed"]) == 1
        assert "absolute path: `/assets/schema_input.json`" in result["failed"][0]

    def test_missing_file(self):
        self.schema["$defs"]["input_output_options"]["properties"]["contrasts"] = {
            "type": "string",
            "format": "file-path",
            "schema": "assets/schema_contrasts.json",
        }
        result = self._lint()
        assert len(result["failed"]) == 1
        assert "Parameter `contrasts` links to a schema that doesn't exist" in result["failed"][0]

    def test_param_called_schema(self):
        self.schema["$defs"]["input_output_options"]["properties"]["schema"] = {"type": "string"}
        result = self._lint()
        assert result["failed"] == []

    def test_no_pipeline_schema(self):
        self.schema_path.unlink()
        lint_obj = nf_core.pipelines.lint.PipelineLint(self.new_pipeline)
        result = lint_obj.schema_references()
        assert result["failed"] == []
        assert result["ignored"] == ["`nextflow_schema.json` not found"]
