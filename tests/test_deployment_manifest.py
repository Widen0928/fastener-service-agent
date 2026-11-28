"""Prevent cloud builds from silently installing an incomplete dependency set."""
from pathlib import Path
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DeploymentManifestTests(unittest.TestCase):
    def test_vercel_manifest_installs_all_local_runtime_dependencies(self):
        local = [line.strip() for line in (ROOT / "requirements.txt").read_text().splitlines()
                 if line.strip() and not line.lstrip().startswith("#")]
        manifest = tomllib.loads((ROOT / "pyproject.toml").read_text())
        deployed = manifest["project"]["dependencies"]
        self.assertTrue(deployed, "Vercel prioritizes pyproject.toml; an empty list breaks runtime imports")
        self.assertCountEqual(deployed, local)
