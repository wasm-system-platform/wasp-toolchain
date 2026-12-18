#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from lib.process import require_tool, run

DEFAULT_MUSL_GIT_URL = "https://github.com/wasm-system-platform/musl-wasp.git"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default="out")
    parser.add_argument("--build", type=Path, default="build")
    parser.add_argument("--musl-src", type=Path)
    parser.add_argument("--musl-git-url", default=DEFAULT_MUSL_GIT_URL)
    parser.add_argument("--musl-ref")
    parser.add_argument("--musl-update", action="store_true")
    parser.add_argument("--llvm-src", type=Path)
    parser.add_argument("--llvm-target", default="wasm32-unknown-unknown")
    parser.add_argument("--download-dir", type=Path)
    parser.add_argument("--target", default="wasm32-wasp-linux")
    parser.add_argument("--clang", default=os.environ.get("CLANG", "clang"))
    parser.add_argument("--clangxx", default=os.environ.get("CLANGXX", "clang++"))
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--enable-cxx", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")

    required = [args.clang, "cmake", "ninja", "make", "llvm-ar", "llvm-ranlib",
                "llvm-nm", "llvm-objdump", "llvm-readelf", "wasm-ld"]
    if args.llvm_src is None or args.musl_src is None:
        required.append("git")
    if args.enable_cxx:
        required.append(args.clangxx)
    for tool in required:
        require_tool(tool)

    out, build = args.out.resolve(), args.build.resolve()
    sources = (args.download_dir or build / "sources").resolve()
    bindir = out / "bin"
    sysroot = out / args.target / "sysroot"
    for path in (bindir, sysroot / "usr/include", sysroot / "usr/lib", build):
        path.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ, WASP_TOOLCHAIN_TARGET=args.target,
               WASP_LLVM_TARGET=args.llvm_target, HOST_CLANG=args.clang,
               HOST_CLANGXX=args.clangxx)
    scripts = ROOT / "scripts"
    run([sys.executable, scripts / "install-wrappers.py", "--target", args.target,
         "--out", out, "--wrappers-dir", ROOT / "wrappers",
         *(["--enable-cxx"] if args.enable_cxx else [])], env=env)

    common = ["--sysroot", sysroot, "--jobs", str(args.jobs),
              "--download-dir", sources]
    musl = [sys.executable, scripts / "build-sysroot.py", *common,
            "--bindir", bindir, "--target", args.target]
    fetch = ["--musl-git-url", args.musl_git_url]
    if args.musl_src:
        fetch.extend(["--musl-src", args.musl_src.resolve()])
    if args.musl_ref:
        fetch.extend(["--musl-ref", args.musl_ref])
    if args.musl_update:
        fetch.append("--musl-update")

    # Stage 1 needs no runtime. Keep its configuration separate.
    run([*musl, "--build-dir", build / "musl-headers", "--headers-only", *fetch],
        env=env)

    rt = [sys.executable, scripts / "build-rt-builtins.py", *common,
          "--build-dir", build / "compiler-rt-builtins",
          "--llvm-target", args.llvm_target, "--clang", args.clang]
    if args.llvm_src:
        rt.extend(["--llvm-src", args.llvm_src.resolve()])
    run(rt, env=env)

    # Reuse exactly the source tree used for the headers, without another pull.
    src = (args.musl_src or sources / "musl-wasp").resolve()
    run([*musl, "--build-dir", build / "musl", "--musl-src", src], env=env)
    run([sys.executable, scripts / "install-extra-includes.py",
         "--include-dir", ROOT / "include", "--sysroot", sysroot], env=env)
    print(f"Done.\nExternal toolchain path: {out}\nBuildroot prefix:        {args.target}"
          f"\nSysroot:                 {sysroot}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
