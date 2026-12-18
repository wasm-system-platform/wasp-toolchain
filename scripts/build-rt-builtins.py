#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.process import run

LLVM_REPO = "https://github.com/llvm/llvm-project.git"
DEFAULT_LLVM_REF = "llvmorg-21.1.8"
REQUIRED = {"__addtf3", "__subtf3", "__multf3", "__divtf3", "__getf2",
            "__fixtfsi", "__floatsitf"}


def ensure_llvm_src(*, llvm_src: Path | None, llvm_ref: str, download_dir: Path) -> Path:
    dst = llvm_src or download_dir / "llvm-project"
    if llvm_src is None and not dst.exists():
        download_dir.mkdir(parents=True, exist_ok=True)
        run(["git", "clone", "--depth", "1", "--branch", llvm_ref, LLVM_REPO, dst])
    if not (dst / "compiler-rt").is_dir():
        raise RuntimeError(f"Missing compiler-rt in {dst} (requested {llvm_ref})")
    return dst.resolve()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llvm-src", type=Path)
    parser.add_argument("--llvm-ref", default=DEFAULT_LLVM_REF)
    parser.add_argument("--download-dir", type=Path)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--sysroot", type=Path, required=True)
    parser.add_argument("--llvm-target", required=True)
    parser.add_argument("--clang", default="clang")
    parser.add_argument("--jobs", type=int, required=True)
    args = parser.parse_args()
    if args.llvm_target.split("-")[0] != "wasm32":
        parser.error("This WASP sysroot requires wasm32 builtins")
    build, root = args.build_dir.resolve(), args.sysroot.resolve()
    sources = (args.download_dir or build.parent / "sources").resolve()
    src = ensure_llvm_src(llvm_src=args.llvm_src, llvm_ref=args.llvm_ref,
                          download_dir=sources)
    if any(build == path or build in path.parents for path in
           (src, root, Path.cwd().resolve(), Path(__file__).resolve())):
        parser.error("Use a dedicated build directory separate from sources and sysroot")
    if build.exists():
        shutil.rmtree(build)
    build.mkdir(parents=True)
    workaround = build / "llvm-import-workaround.cmake"
    workaround.write_text("set_property(GLOBAL PROPERTY TARGET_SUPPORTS_SHARED_LIBS TRUE)\n")
    run([
        "cmake", "-G", "Ninja", src / "compiler-rt",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_SYSTEM_NAME=Generic",
        "-DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY",
        f"-DCMAKE_SYSROOT={root}",
        f"-DCMAKE_C_COMPILER={args.clang}",
        f"-DCMAKE_ASM_COMPILER={args.clang}",
        f"-DCMAKE_C_COMPILER_TARGET={args.llvm_target}",
        f"-DCMAKE_ASM_COMPILER_TARGET={args.llvm_target}",
        f"-DCMAKE_PROJECT_CompilerRT_INCLUDE={workaround}",
        "-DCOMPILER_RT_BUILD_BUILTINS=ON",
        "-DCOMPILER_RT_DEFAULT_TARGET_ONLY=ON",
        "-DCOMPILER_RT_BAREMETAL_BUILD=ON",
        "-DCOMPILER_RT_BUILTINS_ENABLE_PIC=ON",
        "-DCOMPILER_RT_BUILTINS_HIDE_SYMBOLS=ON",
        "-DCOMPILER_RT_BUILD_SANITIZERS=OFF",
        "-DCOMPILER_RT_BUILD_XRAY=OFF",
        "-DCOMPILER_RT_BUILD_LIBFUZZER=OFF",
        "-DCOMPILER_RT_BUILD_PROFILE=OFF",
        "-DCOMPILER_RT_BUILD_MEMPROF=OFF",
        "-DCOMPILER_RT_BUILD_CRT=OFF",
        "-DCOMPILER_RT_BUILD_ORC=OFF",
    ], cwd=build)
    run(["ninja", f"-j{args.jobs}"], cwd=build)

    archives = sorted({p.resolve() for p in build.rglob("libclang_rt.builtins*.a")})
    matches = [p for p in archives if p.name == "libclang_rt.builtins-wasm32.a"]
    if not matches:
        matches = [p for p in archives if p.name == "libclang_rt.builtins.a"]
    if len(matches) != 1:
        raise RuntimeError(f"Cannot identify one wasm32 builtins archive in {archives}")
    archive = matches[0]
    output = subprocess.check_output(
        ["llvm-nm", "--defined-only", "--extern-only", str(archive)], text=True)
    missing = REQUIRED - {line.split()[-1] for line in output.splitlines() if line.strip()}
    if missing:
        raise RuntimeError(f"{archive} lacks {', '.join(sorted(missing))}")
    dst = root / "usr/lib/libclang_rt.builtins-wasm32.a"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(archive, dst)
    libgcc = dst.with_name("libgcc.a")
    if libgcc.exists() or libgcc.is_symlink():
        libgcc.unlink()
    libgcc.symlink_to(dst.name)
    print(dst)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
