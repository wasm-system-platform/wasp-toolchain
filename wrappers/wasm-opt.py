#!/usr/bin/env python3
import os
import shutil
import sys
from pathlib import Path

real = os.environ.get("WASP_REAL_WASM_OPT") or shutil.which("wasm-opt")

if not real:
    sys.exit("wasm-opt not found")

real = Path(real).resolve()

if real == Path(__file__).resolve():
    sys.exit("Recursive wasm-opt invocation")

os.execv(
    str(real),
    [
        str(real),
        "--debuginfo",
        *sys.argv[1:],
    ],
)
