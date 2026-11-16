"""
작은 워크로드 하나를 파형(VCD)과 함께 실행한다. 학습용.

A[i][k] = i*K + k + 1, B[k][j] = k*N + j + 1 처럼 손으로 따라가기 쉬운 값을 쓴다.
tb/tb_gemm_core.v에 `ifdef DUMP 블록을 넣어 두어야 build/core.vcd가 생긴다.

저장소 최상위 폴더에서 실행:
  python scripts/run_one.py                       # 2x2 배열, (M,N,K) = (2,2,3), L = 1
  python scripts/run_one.py --m 3 --lat 3         # 경계 타일과 메모리 지연 보기
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "model"))

import run_core_tests as rct          # noqa: E402  (write_bytes, write_cmds, SOURCES 재사용)
from perf_model import predict_cycles  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rows", type=int, default=2)
    p.add_argument("--cols", type=int, default=2)
    p.add_argument("--m", type=int, default=2)
    p.add_argument("--n", type=int, default=2)
    p.add_argument("--k", type=int, default=3)
    p.add_argument("--lat", type=int, default=1)
    a = p.parse_args()
    M, N, K = a.m, a.n, a.k

    A = [[i * K + k + 1 for k in range(K)] for i in range(M)]
    B = [[k * N + j + 1 for j in range(N)] for k in range(K)]
    C = [[sum(A[i][k] * B[k][j] for k in range(K)) for j in range(N)] for i in range(M)]
    if max(max(r) for r in A + B) > 127:
        sys.exit("값이 INT8 범위를 넘는다. M, N, K를 줄일 것")

    base_a = 0
    base_b = rct.align_up(base_a + M * K)
    base_c = rct.align_up(base_b + K * N)
    mem = [0] * rct.MEM_BYTES
    for i in range(M):
        for k in range(K):
            mem[base_a + i * K + k] = A[i][k]
    for j in range(N):                 # B는 전치(N x K)로 저장
        for k in range(K):
            mem[base_b + j * K + k] = B[k][j]
    expect = list(mem)
    for i in range(M):
        for j in range(N):
            w = C[i][j] & 0xFFFFFFFF
            for b in range(4):
                expect[base_c + (i * N + j) * 4 + b] = (w >> (8 * b)) & 0xFF

    rct.BUILD.mkdir(exist_ok=True)
    rct.write_bytes(rct.BUILD / "mem_init.hex", mem)
    rct.write_bytes(rct.BUILD / "mem_expect.hex", expect)
    rct.write_cmds(rct.BUILD / "cmds.hex", [(M, N, K, base_a, base_b, base_c)])

    print(f"A = {A}\nB = {B}\nC = {C}")
    print(f"base_a = {base_a}, base_b = {base_b}, base_c = {base_c}")
    print(f"사이클 모델 예측: {predict_cycles(M, N, K, a.rows, a.cols, 1, a.lat)}")

    sim = rct.BUILD / "sim_one"
    cmd = ["iverilog", "-g2005", "-DDUMP",
           f"-Ptb_gemm_core.ROWS={a.rows}", f"-Ptb_gemm_core.COLS={a.cols}",
           f"-Ptb_gemm_core.RD_LAT={a.lat}", "-o", str(sim)] + rct.SOURCES
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stdout + r.stderr)
    r = subprocess.run(["vvp", "-n", str(sim)], cwd=ROOT, capture_output=True, text=True)
    print("\n".join(l for l in (r.stdout + r.stderr).splitlines() if "readmemh" not in l))
    print("파형: build/core.vcd (gtkwave build/core.vcd)")


if __name__ == "__main__":
    main()
