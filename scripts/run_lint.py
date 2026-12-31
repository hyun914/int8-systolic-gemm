"""Verilator lint for the RTL (runs in Docker).

    python scripts/run_lint.py          only new warnings (reviewed ones are in lint_waiver.vlt)
    python scripts/run_lint.py --all    every warning
"""
import argparse
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
IMAGE = "hpretl/iic-osic-tools:latest"
VERILATOR = "/foss/tools/bin/verilator"
FILES = ["gemm_core", "systolic_array", "PE", "requant", "load_seq", "bank_buffer", "edge_feeder"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="show the reviewed warnings too")
    args = ap.parse_args()

    cmd = ["docker", "run", "--rm", "-v", f"{ROOT}:/w:ro", "-w", "/w", "--entrypoint", VERILATOR, IMAGE,
           "--lint-only", "-Wall", "--top-module", "gemm_core"]
    if not args.all:
        cmd.append("scripts/lint_waiver.vlt")
    cmd += [f"RTL/{f}.v" for f in FILES]

    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        sys.exit("docker not found")
    out = r.stdout + r.stderr
    warnings = len(re.findall(r"^%Warning", out, re.M))
    errors = len([l for l in out.splitlines()
                  if l.startswith("%Error") and "Exiting due to" not in l])

    if r.returncode != 0:
        print(out)
        if warnings == 0 and errors == 0:
            sys.exit("lint did not run: check that Docker Desktop is running")
    print(f"lint: {errors} errors, {warnings} warnings")
    sys.exit(1 if errors or warnings else 0)


if __name__ == "__main__":
    main()
