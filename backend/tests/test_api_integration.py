"""Run the API acceptance flow in a fresh process and data directory."""
from __future__ import annotations

import subprocess
import sys
import unittest
import os
from pathlib import Path


class ApiIntegrationTests(unittest.TestCase):
    def test_fresh_installation_and_core_roles(self) -> None:
        backend_dir = Path(__file__).resolve().parents[1]
        scenario = backend_dir / "tests" / "acceptance_scenario.py"
        result = subprocess.run(
            [sys.executable, str(scenario)], cwd=backend_dir,
            env={**os.environ, "PYTHONPATH": str(backend_dir),
                 "PYTHONIOENCODING": "utf-8"},
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120, check=False,
        )
        self.assertEqual(result.returncode, 0, (result.stdout or "") + "\n" + (result.stderr or ""))


if __name__ == "__main__":
    unittest.main()
