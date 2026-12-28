import shutil
import tempfile
from pathlib import Path
from unittest import TestCase

import pytest

from nf_core.utils import Pipeline

from .utils import create_tmp_pipeline


class TestPipelines(TestCase):
    _class_tmp_dir: Path
    template_dir: Path
    pipeline_name: str

    @classmethod
    def setUpClass(cls) -> None:
        """Create the pipeline once per class, as this is slow"""
        super().setUpClass()
        cls._class_tmp_dir, cls.template_dir, cls.pipeline_name, _ = create_tmp_pipeline()
        cls.addClassCleanup(shutil.rmtree, cls._class_tmp_dir)

    def setUp(self) -> None:
        """Give each test its own copy of the pipeline"""
        self.tmp_dir = Path(tempfile.mkdtemp())
        shutil.copytree(self._class_tmp_dir, self.tmp_dir, symlinks=True, dirs_exist_ok=True)
        self.pipeline_dir = self.tmp_dir / self.pipeline_name
        self.pipeline_obj = Pipeline(self.pipeline_dir)
        self.pipeline_obj._load()

    def tearDown(self) -> None:
        """Remove the test pipeline directory"""
        shutil.rmtree(self.tmp_dir)

    def _make_pipeline_copy(self):
        """Make a copy of the test pipeline that can be edited

        Returns: Path to new temp directory with pipeline"""
        new_pipeline = self.tmp_dir / "nf-core-testpipeline-copy"
        shutil.copytree(self.pipeline_dir, new_pipeline)
        return new_pipeline

    @pytest.fixture(autouse=True)
    def _use_caplog(self, caplog):
        self.caplog = caplog
