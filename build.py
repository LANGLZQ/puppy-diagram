#!/usr/bin/env python3
import subprocess, sys
cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
       "--name", "puppy-diagram", "--collect-all", "diagramcore", "puppy_diagram.py"]
print("Running:", " ".join(cmd)); raise SystemExit(subprocess.call(cmd))
