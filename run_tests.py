"""Run native per-model regression suites and unified HA entry tests in isolation."""
from pathlib import Path
import os
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"}
for folder in sorted((ROOT/"tests").iterdir()):
    if folder.is_dir() and not folder.name.startswith(".") and (folder/"legacy_config_flow.py").exists():
        print(f"== {folder.name}",flush=True)
        subprocess.run([sys.executable,"-m","unittest","discover","-s",str(folder),"-q"],cwd=ROOT,env=env,check=True)
print("== unified entry point",flush=True)
subprocess.run([sys.executable,"-m","unittest","discover","-s",str(ROOT/"tests"),"-p","test_unified.py","-q"],cwd=ROOT,env=env,check=True)

print("== sidebar panel lifecycle and data",flush=True)
subprocess.run([sys.executable,"-m","unittest","discover","-s",str(ROOT/"tests"),"-p","test_dashboard.py","-q"],cwd=ROOT,env=env,check=True)
