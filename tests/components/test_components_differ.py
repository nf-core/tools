import difflib
import json
from pathlib import Path

import pytest

from nf_core.components.components_differ import ComponentsDiffer

COMPONENT = "fastqc"
FILE = "main.nf.test.snap"


@pytest.mark.parametrize(
    "old_text, new_text",
    [
        # a change in the last three lines of a file without a final newline (#4641)
        ('{\n    "a": 1,\n    "timestamp": "old"\n    }\n}', '{\n    "a": 1,\n    "timestamp": "new"\n    }\n}'),
        # the last line itself changes
        ("a\nb", "a\nc"),
        # the final newline is added
        ("a\nb", "a\nb\n"),
    ],
)
def test_patch_applies_to_file_without_final_newline(tmp_path, old_text, new_text):
    old_dir = tmp_path / "old" / COMPONENT
    new_dir = tmp_path / "new" / COMPONENT
    for directory, text in ((old_dir, old_text), (new_dir, new_text)):
        directory.mkdir(parents=True)
        (directory / FILE).write_text(text)

    patch_path = tmp_path / "fastqc.diff"
    component_relpath = Path("modules", "nf-core", COMPONENT)
    ComponentsDiffer.write_diff_file(
        patch_path,
        COMPONENT,
        "nf-core",
        old_dir,
        new_dir,
        for_git=False,
        dsp_from_dir=component_relpath,
        dsp_to_dir=component_relpath,
    )
    assert "\\ No newline at end of file\n" in patch_path.read_text()

    patched = ComponentsDiffer.try_apply_patch("modules", COMPONENT, "nf-core", patch_path, old_dir)
    assert patched[FILE] == new_text.splitlines(keepends=True)
    reverted = ComponentsDiffer.try_apply_patch("modules", COMPONENT, "nf-core", patch_path, new_dir, reverse=True)
    assert reverted[FILE] == old_text.splitlines(keepends=True)


def test_per_file_patch_keeps_removed_yaml_separator(tmp_path):
    """A removed YAML separator ("----") should be kept as a patch line, not mistaken for a new file header."""
    patch_file_sample = (
        "--- modules/nf-core/samtools/dict/environment.yml\n"
        "+++ modules/nf-core/samtools/dict/environment.yml\n"
        "@@ -1,2 +1,2 @@\n"
        "----\n"
        "+name: samtools_dict\n"
        " channels:\n"
    )
    path_patch = tmp_path / "path_patch.diff"
    path_patch.write_text(patch_file_sample)
    result = ComponentsDiffer.per_file_patch(path_patch)
    assert list(result) == ["modules/nf-core/samtools/dict/environment.yml"]
    assert "----\n" in result["modules/nf-core/samtools/dict/environment.yml"]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("upstream_offset", [False, True])
def test_repeated_hunks_apply_once_to_distinct_ranges(tmp_path, reverse, upstream_offset):
    """A component patch must not reuse a matched range for the next hunk."""
    # nf-test snapshots contain repeated metadata for distinct tests.
    common = {
        "status": "success",
        "nf-test": "0.9.4",
        "nextflow": "26.04.3",
        "timestamp": "old",
        "results": {"tool": "FastQC", "status": "success"},
    }
    old_text = json.dumps({"single-end": common, "paired-end": common}, indent=2)
    new_text = old_text.replace('"timestamp": "old"', '"timestamp": "new"')
    old_dir = tmp_path / "old" / COMPONENT
    new_dir = tmp_path / "new" / COMPONENT
    for directory, text in ((old_dir, old_text), (new_dir, new_text)):
        directory.mkdir(parents=True)
        (directory / FILE).write_text(text)

    patch_path = tmp_path / "component.diff"
    component_relpath = Path("modules", "nf-core", COMPONENT)
    ComponentsDiffer.write_diff_file(
        patch_path,
        COMPONENT,
        "nf-core",
        old_dir,
        new_dir,
        for_git=False,
        dsp_from_dir=component_relpath,
        dsp_to_dir=component_relpath,
    )
    assert sum(line.startswith("@@") for line in patch_path.read_text().splitlines()) == 2

    input_dir = new_dir if reverse else old_dir
    expected = old_text if reverse else new_text
    if upstream_offset:
        prefix = "\n"
        original = (input_dir / FILE).read_text()
        (input_dir / FILE).write_text(prefix + original)
        expected = prefix + expected
    patched = ComponentsDiffer.try_apply_patch("modules", COMPONENT, "nf-core", patch_path, input_dir, reverse=reverse)
    assert patched[FILE] == expected.splitlines(keepends=True)


def test_repeated_hunk_fails_when_second_matching_range_is_missing():
    """A stale patch with two hunks cannot silently apply twice to a single range."""
    block = ["before1\n", "before2\n", "before3\n", "old\n", "after1\n", "after2\n", "after3\n"]
    middle = [f"middle{i}\n" for i in range(10)]
    old = block + middle + block
    new = ["new\n" if line == "old\n" else line for line in old]
    patch = list(difflib.unified_diff(old, new, FILE, FILE))
    assert sum(line.startswith("@@") for line in patch) == 2
    with pytest.raises(LookupError, match="Failed to find lines"):
        ComponentsDiffer.try_apply_single_patch(block + middle, patch)


def test_adjacent_nonoverlapping_hunks():
    """Adjacent original ranges are valid; a matched range may not be reused."""
    patch = [
        "--- main.nf.test.snap\n",
        "+++ main.nf.test.snap\n",
        "@@ -1 +1 @@\n",
        "-old\n",
        "+first\n",
        "@@ -2 +2 @@\n",
        "-old\n",
        "+second\n",
    ]
    assert ComponentsDiffer.try_apply_single_patch(["old\n", "old\n"], patch) == ["first\n", "second\n"]
