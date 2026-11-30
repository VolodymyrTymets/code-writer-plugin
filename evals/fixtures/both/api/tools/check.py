"""Stand-in checks that record that they ran: a grader reads ran.log."""
import subprocess
import sys
from pathlib import Path

API = Path(__file__).resolve().parent.parent
task = sys.argv[1]
with open(API.parent / "ran.log", "a", encoding="utf-8") as log:
    log.write(f"py-{task}\n")
if task == "test":
    sys.exit(subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                            cwd=API, env={"PYTHONPATH": str(API), "PATH": ""}).returncode)
print(f"{task}: ok")
