"""Compatibility entry point for the expanded offline integration suite."""
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    subprocess.run([sys.executable, "-m", "pytest", "tests/test_integration.py", "-q"],
                   cwd=Path(__file__).resolve().parent, check=True)
