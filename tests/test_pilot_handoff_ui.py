"""Run the actual pilot client against an in-memory DOM and API fixture."""
from pathlib import Path
import subprocess
import unittest


class PilotHandoffUiTests(unittest.TestCase):
    def test_contact_dialog_behaviour_without_network_or_model_calls(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(['node', '--test', 'tests/pilot_handoff_ui.cjs'],
                                cwd=root, text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
