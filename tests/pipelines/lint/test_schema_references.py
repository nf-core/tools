import json

from nf_core.utils import NFCoreYamlLintConfig

from ..test_lint import TestLint

JSON_SCHEMA = {"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "array"}


class TestLintSchemaReferences(TestLint):
    def setUp(self) -> None:
        super().setUp()
        self.schema_path = self.pipeline_dir / "nextflow_schema.json"
        self.schema = json.loads(self.schema_path.read_text())

    def _params(self) -> dict:
        return self.schema["$defs"]["input_output_options"]["properties"]

    def _write_json(self, path: str, data: dict) -> None:
        (self.pipeline_dir / path).parent.mkdir(parents=True, exist_ok=True)
        (self.pipeline_dir / path).write_text(json.dumps(data, indent=4))

    def _lint(self, lint_config: NFCoreYamlLintConfig | None = None) -> dict[str, list[str]]:
        self.schema_path.write_text(json.dumps(self.schema, indent=4))
        self.lint_obj.lint_config = lint_config
        return self.lint_obj.schema_references()

    def test_template_passes(self):
        result = self._lint()
        assert result["failed"] == []
        assert "`input` in `nextflow_schema.json` links to `assets/schema_input.json`" in result["passed"]

    def test_unlinked_samplesheet_schema(self):
        del self._params()["input"]["schema"]
        result = self._lint()
        assert len(result["failed"]) == 1
        assert result["failed"][0].startswith("`assets/schema_input.json` is not linked")

    def test_linked_other_schema(self):
        self._write_json("assets/schema_contrasts.json", JSON_SCHEMA)
        self._params()["contrasts"] = {"type": "string", "schema": "assets/schema_contrasts.json"}
        result = self._lint()
        assert result["failed"] == []

    def test_unlinked_schema_ignored_in_config(self):
        self._write_json("assets/schema_input_genome.json", JSON_SCHEMA)
        result = self._lint(NFCoreYamlLintConfig(schema_references=["assets/schema_input_genome.json"]))
        assert result["failed"] == []
        assert result["ignored"] == ["`assets/schema_input_genome.json` is not linked from `nextflow_schema.json`"]

    def test_json_that_is_not_a_schema(self):
        self._write_json("assets/settings.json", {"$schema": "https://example.com/settings.schema.json"})
        self._write_json("assets/data.json", {"key": "value"})
        result = self._lint()
        assert result["failed"] == []

    def test_schema_linked_from_linked_schema(self):
        samplesheet_schema = json.loads((self.pipeline_dir / "assets" / "schema_input.json").read_text())
        samplesheet_schema["items"]["properties"]["design"] = {"type": "string", "schema": "schema_design.json"}
        self._write_json("assets/schema_input.json", samplesheet_schema)
        self._write_json("assets/schema_design.json", JSON_SCHEMA)
        result = self._lint()
        assert result["failed"] == []
        assert "`design` in `assets/schema_input.json` links to `assets/schema_design.json`" in result["passed"]

    def test_absolute_path(self):
        self._params()["input"]["schema"] = "/assets/schema_input.json"
        result = self._lint()
        assert len(result["failed"]) == 1
        assert "absolute path: `/assets/schema_input.json`" in result["failed"][0]

    def test_missing_file(self):
        self._params()["contrasts"] = {"type": "string", "schema": "assets/schema_contrasts.json"}
        result = self._lint()
        assert len(result["failed"]) == 1
        assert "`contrasts` in `nextflow_schema.json` links to a schema that doesn't exist" in result["failed"][0]

    def test_unlinked_schema_in_assets_subdir(self):
        self._write_json("assets/schemas/input.json", JSON_SCHEMA)
        result = self._lint()
        assert len(result["failed"]) == 1
        assert result["failed"][0].startswith("`assets/schemas/input.json` is not linked")

    def test_unlinked_schema_outside_assets(self):
        self._write_json("subworkflows/local/utils/schema.json", JSON_SCHEMA)
        result = self._lint()
        assert result["failed"] == []

    def test_link_to_binary_file(self):
        (self.pipeline_dir / "assets" / "samplesheet.xlsx").write_bytes(b"\x80\x81\xff")
        self._params()["contrasts"] = {"type": "string", "schema": "assets/samplesheet.xlsx"}
        result = self._lint()
        assert len(result["failed"]) == 1
        assert result["failed"][0].startswith("Could not parse `assets/samplesheet.xlsx`")

    def test_param_called_schema(self):
        self._params()["schema"] = {"type": "string"}
        result = self._lint()
        assert result["failed"] == []

    def test_schema_key_in_default_is_not_a_link(self):
        self._params()["options"] = {"type": "object", "default": {"schema": "not/a/link.json"}}
        result = self._lint()
        assert result["failed"] == []

    def test_invalid_pipeline_schema(self):
        self.schema_path.write_text('{"type": "object",}')
        result = self.lint_obj.schema_references()
        assert len(result["failed"]) == 1
        assert result["failed"][0].startswith("Could not parse `nextflow_schema.json`")

    def test_no_pipeline_schema(self):
        self.schema_path.unlink()
        result = self.lint_obj.schema_references()
        assert result["failed"] == []
        assert result["ignored"] == ["`nextflow_schema.json` not found"]
