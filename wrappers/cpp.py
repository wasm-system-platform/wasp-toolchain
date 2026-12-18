#!/usr/bin/env python3
from pathlib import Path
import os
import sys


def main() -> int:
    wrapper = Path(__file__).resolve()
    target = wrapper.name.removesuffix("-cpp")
    cc = wrapper.with_name(f"{target}-cc")

    os.environ.setdefault("WASP_TOOLCHAIN_TARGET", target)
    os.execv(cc, [str(cc), "-E", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
