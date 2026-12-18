#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.process import run

DEFAULT_MUSL_GIT_URL = "https://github.com/wasm-system-platform/musl-wasp.git"


def ensure_musl_source(*, musl_src: Path | None, download_dir: Path,
                       git_url: str, git_ref: str | None, update: bool) -> Path:
    if musl_src is not None:
        dst = musl_src.resolve()
    else:
        download_dir.mkdir(parents=True, exist_ok=True)
        dst = download_dir / "musl-wasp"
        if not dst.exists():
            run(["git", "clone", git_url, dst])
        elif update:
            run(["git", "fetch", "--tags", "--prune"], cwd=dst)
        if git_ref:
            run(["git", "checkout", git_ref], cwd=dst)
        elif update:
            run(["git", "pull", "--ff-only"], cwd=dst)
    if not (dst / "configure").is_file():
        raise RuntimeError(f"Missing musl configure in {dst}")
    return dst.resolve()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--musl-src", type=Path)
    parser.add_argument("--musl-git-url", default=DEFAULT_MUSL_GIT_URL)
    parser.add_argument("--musl-ref")
    parser.add_argument("--musl-update", action="store_true")
    parser.add_argument("--headers-only", action="store_true")
    parser.add_argument("--download-dir", type=Path)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--sysroot", type=Path, required=True)
    parser.add_argument("--bindir", type=Path, required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--jobs", type=int, required=True)
    args = parser.parse_args()
    build, root, bindir = args.build_dir.resolve(), args.sysroot.resolve(), args.bindir.resolve()
    sources = (args.download_dir or build.parent / "sources").resolve()
    src = ensure_musl_source(musl_src=args.musl_src, download_dir=sources,
                             git_url=args.musl_git_url, git_ref=args.musl_ref,
                             update=args.musl_update)
    builtins = root / "usr/lib/libclang_rt.builtins-wasm32.a"
    if not args.headers_only and not builtins.is_file():
        raise RuntimeError(f"Build compiler-rt before linking musl. Missing {builtins}")
    if any(build == path or build in path.parents for path in
           (src, root, bindir, Path.cwd().resolve(), Path(__file__).resolve())):
        parser.error("Use a dedicated build directory separate from sources and sysroot")
    if build.exists():
        shutil.rmtree(build)
    build.mkdir(parents=True)
    prefix = str(bindir / (args.target + "-"))
    env = dict(os.environ, CC=prefix+"cc", AR=prefix+"ar", RANLIB=prefix+"ranlib")
    if not args.headers_only:
        env["LIBCC"] = str(builtins)
    run([src / "configure", f"CROSS_COMPILE={prefix}", f"--target={args.target}",
         "--prefix=/usr", "--syslibdir=/usr/lib",
         "--disable-shared" if args.headers_only else "--enable-shared"],
        cwd=build, env=env)
    if args.headers_only:
        run(["make", f"DESTDIR={root}", "install-headers"], cwd=build, env=env)
        return 0

    # Override config.mak for both invocations, including possible install relinks.
    make = ["make", f"LIBCC={builtins}"]
    run([*make, f"-j{args.jobs}", "all"], cwd=build, env=env)
    if not (build / "lib/libc.so").is_file():
        raise RuntimeError("The musl build did not produce lib/libc.so")
    run([*make, f"DESTDIR={root}", "install"], cwd=build, env=env)
    if not (root / "usr/lib/libc.so").is_file():
        raise RuntimeError("Missing installed usr/lib/libc.so")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
