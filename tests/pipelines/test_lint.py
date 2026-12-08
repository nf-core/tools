"""Some tests covering the linting code."""

import json
from pathlib import Path

import pytest
import yaml

import nf_core.pipelines.lint
import nf_core.utils
from nf_core.components.lint import ComponentLint
from nf_core.pipelines.create.create import PipelineCreate
from nf_core.utils import NFCoreTemplateConfig, NFCoreYamlLintConfig

from ..test_pipelines import TestPipelines
from ..utils import with_temporary_folder


@pytest.mark.parametrize("release_mode", [False, True])
@pytest.mark.parametrize("test_name", ["included_configs", "version_consistency"])
@pytest.mark.parametrize("enabled", [False, True])
def test_load_release_lint_config(tmp_path, caplog, release_mode, test_name, enabled):
    """Release checks are valid configuration even when they are not active."""
    (tmp_path / ".nf-core.yml").write_text(yaml.safe_dump({"lint": {test_name: enabled}}))
    lint_obj = nf_core.pipelines.lint.PipelineLint(tmp_path, release_mode=release_mode)
    active_tests = lint_obj.lint_tests.copy()

    assert lint_obj._load_lint_config()
    assert lint_obj.lint_tests == active_tests
    assert (test_name in lint_obj.lint_tests) == release_mode
    assert lint_obj.lint_config is not None
    assert lint_obj.lint_config[test_name] is enabled
    assert "unrecognised test name" not in caplog.text


@pytest.mark.parametrize("release_mode", [False, True])
@pytest.mark.parametrize("value", [False, None])
def test_load_unknown_lint_config(tmp_path, caplog, release_mode, value):
    """A real typo remains invalid alongside a recognised release check."""
    (tmp_path / ".nf-core.yml").write_text(
        yaml.safe_dump({"lint": {"included_configs": False, "included_config_typo": value}})
    )
    lint_obj = nf_core.pipelines.lint.PipelineLint(tmp_path, release_mode=release_mode)

    assert not lint_obj._load_lint_config()
    assert "Found unrecognised test name 'included_config_typo'" in caplog.text
    assert "Found unrecognised test name 'included_configs'" not in caplog.text


@pytest.mark.parametrize("release_mode", [False, True])
@pytest.mark.parametrize("is_pipeline", [False, True])
@pytest.mark.parametrize("component_type", ["module", "subworkflow"])
def test_component_lint_config_is_not_changed(tmp_path, caplog, release_mode, is_pipeline, component_type):
    """Pipeline validation must not change shared parsing or component selection."""
    get_tests = getattr(ComponentLint, f"get_all_{component_type}_lint_tests")
    component_tests = get_tests(is_pipeline=is_pipeline)
    (tmp_path / ".nf-core.yml").write_text(yaml.safe_dump({"lint": dict.fromkeys(component_tests, False)}))
    (tmp_path / "modules.json").write_text("{}\n")
    lint_obj = nf_core.pipelines.lint.PipelineLint(tmp_path, release_mode=release_mode)
    active_tests = lint_obj.lint_tests.copy()

    assert lint_obj._load_lint_config()
    assert lint_obj.lint_tests == active_tests
    assert "unrecognised test name" not in caplog.text

    # Component-only keys are not fields of the shared pipeline config model.
    assert lint_obj.lint_config is not None
    assert lint_obj.lint_config.model_dump(exclude_none=True) == {}
    component = ComponentLint.__new__(ComponentLint)
    component.directory = tmp_path
    component.lint_tests = component_tests.copy()
    component.set_up_pipeline_files()
    assert component.lint_tests == component_tests


@pytest.mark.parametrize("release_mode", [False, True])
def test_generated_template_lint_keys_are_recognised(tmp_path, caplog, release_mode):
    """Every feature's generated skip config must contain only known lint keys."""
    template_path = Path(nf_core.__file__).parent / "pipelines" / "create" / "template_features.yml"
    features = yaml.safe_load(template_path.read_text())
    feature_names = {name for section in features.values() for name in section["features"]}
    for feature in sorted(feature_names):
        outdir = tmp_path / feature
        outdir.mkdir()
        (outdir / ".nf-core.yml").write_text(
            yaml.safe_dump({"template": {"org": "custom", "skip_features": [feature]}})
        )
        creator = PipelineCreate.__new__(PipelineCreate)
        creator.outdir = outdir
        creator.config = NFCoreTemplateConfig(org="custom", skip_features=[feature])
        creator.skip_areas = []
        creator.template_features_yml = features
        creator.fix_linting()

        serialized_lint = yaml.safe_load((outdir / ".nf-core.yml").read_text())["lint"]
        assert set(serialized_lint) <= NFCoreYamlLintConfig.model_fields.keys(), feature
        lint_obj = nf_core.pipelines.lint.PipelineLint(outdir, release_mode=release_mode)
        assert lint_obj._load_lint_config(), feature
        if feature == "rocrate":
            assert serialized_lint == {"files_unchanged": [".prettierignore"]}
    assert "unrecognised test name" not in caplog.text


@pytest.mark.parametrize("config", [None, {"template": {"org": "custom"}}, {"lint": None}, {"lint": {}}])
def test_load_lint_config_without_checks(tmp_path, config):
    if config is not None:
        (tmp_path / ".nf-core.yml").write_text(yaml.safe_dump(config))
    assert nf_core.pipelines.lint.PipelineLint(tmp_path)._load_lint_config()


class TestLint(TestPipelines):
    """Class for lint tests"""

    def setUp(self) -> None:
        super().setUp()
        self.lint_obj = nf_core.pipelines.lint.PipelineLint(self.pipeline_dir)


##########################
# CORE lint.py FUNCTIONS #
##########################
class TestPipelinesLint(TestLint):
    def test_run_linting_function(self):
        """Run the run_linting() function in lint.py

        We don't really check any of this code as it's just a series of function calls
        and we're testing each of those individually. This is mostly to check for syntax errors."""
        nf_core.pipelines.lint.run_linting(self.pipeline_dir, False)

    def test_init_pipeline_lint(self):
        """Simply create a PipelineLint object.

        This checks that all of the lint test imports are working properly,
        we also check that the git sha was found and that the release flag works properly
        """
        lint_obj = nf_core.pipelines.lint.PipelineLint(self.pipeline_dir, True)

        # Tests that extra test is added for release mode
        assert "version_consistency" in lint_obj.lint_tests
        assert lint_obj.git_sha
        # Tests that parent nf_core.utils.Pipeline class __init__() is working to find git hash
        assert len(lint_obj.git_sha) > 0

    def test_load_lint_config_not_found(self):
        """Try to load a linting config file that doesn't exist"""
        assert self.lint_obj._load_lint_config()
        assert self.lint_obj.lint_config is not None
        assert self.lint_obj.lint_config.model_dump(exclude_none=True) == {}

    def test_load_lint_config_ignore_all_tests(self):
        """Try to load a linting config file that ignores all tests"""

        # Make a copy of the test pipeline and create a lint object
        new_pipeline = self._make_pipeline_copy()
        lint_obj = nf_core.pipelines.lint.PipelineLint(new_pipeline)

        # Make a config file listing all test names
        config_dict = {"repository_type": "pipeline", "lint": dict.fromkeys(lint_obj.lint_tests, False)}
        with open(Path(new_pipeline, ".nf-core.yml"), "w") as fh:
            yaml.dump(config_dict, fh)

        # Load the new lint config file and check
        lint_obj._load_lint_config()
        assert lint_obj.lint_config is not None
        assert sorted(lint_obj.lint_config.model_dump(exclude_none=True)) == sorted(lint_obj.lint_tests)

        # Try running linting and make sure that all tests are ignored
        lint_obj._lint_pipeline()
        assert len(lint_obj.passed) == 0
        assert len(lint_obj.warned) == 0
        assert len(lint_obj.failed) == 0
        assert len(lint_obj.ignored) == len(lint_obj.lint_tests)

    @with_temporary_folder
    def test_json_output(self, tmp_dir):
        """
        Test creation of a JSON file with lint results

        Expected JSON output:
        {
            "nf_core_tools_version": "1.10.dev0",
            "date_run": "2020-06-05 10:56:42",
            "tests_pass": [
                [ 1, "This test passed"],
                [ 2, "This test also passed"]
            ],
            "tests_warned": [
                [ 2, "This test gave a warning"]
            ],
            "tests_failed": [],
            "num_tests_pass": 2,
            "num_tests_warned": 1,
            "num_tests_failed": 0,
            "has_tests_pass": true,
            "has_tests_warned": true,
            "has_tests_failed": false
        }
        """
        self.lint_obj.passed.append(("test_one", "This test passed"))
        self.lint_obj.passed.append(("test_two", "This test also passed"))
        self.lint_obj.warned.append(("test_three", "This test gave a warning"))

        # Make a temp dir for the JSON output
        json_fn = Path(tmp_dir, "lint_results.json")
        self.lint_obj._save_json_results(json_fn)

        # Load created JSON file and check its contents
        with open(json_fn) as fh:
            try:
                saved_json = json.load(fh)
            except json.JSONDecodeError as e:
                raise UserWarning(f"Unable to load JSON file '{json_fn}' due to error {e}") from e
        assert saved_json["num_tests_pass"] > 0
        assert saved_json["num_tests_warned"] > 0
        assert saved_json["num_tests_ignored"] == 0
        assert saved_json["num_tests_failed"] == 0
        assert saved_json["has_tests_pass"]
        assert saved_json["has_tests_warned"]
        assert not saved_json["has_tests_ignored"]
        assert not saved_json["has_tests_failed"]

    def test_load_tools_config_malformed_lint(self):
        """load_tools_config raises AssertionError for invalid lint config

        pipeline_todos is typed bool | None but given a list value,
        which should fail pydantic validation.
        """
        new_pipeline = self._make_pipeline_copy()
        nf_core_yml_path = Path(new_pipeline, ".nf-core.yml")
        with open(nf_core_yml_path) as fh:
            config = yaml.safe_load(fh)
        if "lint" not in config or config["lint"] is None:
            config["lint"] = {}
        config["lint"]["pipeline_todos"] = ["README.md", "main.nf"]
        with open(nf_core_yml_path, "w") as fh:
            yaml.dump(config, fh)

        with self.assertRaises(AssertionError) as cm:
            nf_core.utils.load_tools_config(new_pipeline)
        assert "is invalid" in str(cm.exception)
        assert "lint.pipeline_todos" in str(cm.exception)
        assert "Got instead" in str(cm.exception)

    def test_wrap_quotes(self):
        md = self.lint_obj._wrap_quotes(["one", "two", "three"])
        assert md == "`one` or `two` or `three`"

    def test_sphinx_md_files(self):
        """Check that we have .md files for all lint module code,
        and that there are no unexpected files (eg. deleted lint tests)
        To auto-generate the doc files for linting, you can run: `python docs/api/make_lint_md.py`"""

        docs_basedir = Path(Path(__file__).parent.parent.parent, "docs", "api", "_src", "pipeline_lint_tests")

        # Get list of existing .md files
        existing_docs = []
        existing_docs = [
            str(Path(docs_basedir, fn))
            for fn in Path(docs_basedir).iterdir()
            if fn.match("*.md") and not fn.match("index.md")
        ]

        # Check .md files against each test name
        lint_obj = nf_core.pipelines.lint.PipelineLint("", True)
        for test_name in lint_obj.lint_tests:
            fn = Path(docs_basedir, f"{test_name}.md")
            assert fn.exists(), f"Could not find lint docs .md file: {fn}"
            existing_docs.remove(str(fn))

        # Check that we have no remaining .md files that we didn't expect
        assert len(existing_docs) == 0, f"Unexpected lint docs .md files found: {', '.join(existing_docs)}"
