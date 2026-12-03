import pytest

from nf_core.components.nfcore_component import NFCoreComponent
from nf_core.modules.lint import ModuleLint


@pytest.mark.parametrize(
    ("other_name", "other_org", "other_pin", "other_tools", "expected"),
    [
        ("suite/two", "nf-core", "suite=1.0", "[]", {"module_suite_version", "module_suite_tools"}),
        ("suite/two", "nf-core", "suite==2.0", "[secondary, suite]", set()),
        ("suite/two", "nf-core", "suite=2.0=build3", "[other]", {"module_suite_tools"}),
        ("suite/two", "nf-core", "unrelated=2.0", "[]", {"module_suite_tools"}),
        ("suite/two", "different", "suite=1.0", "[]", set()),
        ("unrelated/two", "nf-core", "suite=1.0", "[]", set()),
    ],
)
def test_module_suite_lint(tmp_path, other_name, other_org, other_pin, other_tools, expected):
    def component(name, org, dependency, tools):
        folder = tmp_path / "modules" / org / name
        folder.mkdir(parents=True)
        (folder / "main.nf").write_text('process EXAMPLE {\n  script:\n  """true"""\n}\n')
        (folder / "environment.yml").write_text(f"dependencies: ['bioconda::{dependency}']\n")
        (folder / "meta.yml").write_text(f"tools: {tools}\n")
        return NFCoreComponent(name, None, folder, "modules", tmp_path, "modules")

    current = component("suite/one", "nf-core", "suite=2.0", "[suite, secondary]")
    sibling = component(other_name, other_org, other_pin, other_tools)

    lint = ModuleLint.__new__(ModuleLint)
    lint.repo_type = "modules"
    lint.fix = lint.fail_warned = False
    lint.lint_tests = ["module_suite_version"]
    lint.all_remote_components = [current, sibling]
    lint.registry = ()
    lint.passed = []
    lint.warned = []
    lint.failed = []
    lint.lint_module(current, None)

    assert not lint.failed
    assert {warning.lint_test for warning in lint.warned} == expected
