"""Business cards execute the real local/customer scripts without network."""
from pathlib import Path
import subprocess
import unittest


class BusinessUiTests(unittest.TestCase):
    def test_explicit_confirmation_and_context_isolation(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(['node', '--test', 'tests/pilotbusiness_ui.cjs'],
                                cwd=root, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
