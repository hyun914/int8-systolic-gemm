"""
INT8 끝값(-128, 127)으로 gemm_core 결과를 검사한다.

4x4 배열, (M,N,K) = (4,4,64)에서 A와 B를 각각 한 값으로 채워 세 명령을 연속 실행한다.
-128 x -128은 부호 없이 곱해도 같은 값이 나오므로, -128 x 127로 부호 처리를 따로 확인한다.

실행:
  python scripts/run_int8_edge.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_core_tests as rct  # noqa: E402

K = rct.K_MAX
CASES = [  # (이름, A 값, B 값)
    ("-128 x -128", -128, -128),
    ("-128 x  127", -128, 127),
    (" 127 x  127", 127, 127),
]
M = N = 4

mem = [0] * rct.MEM_BYTES
expect_list = []
cmds = []
addr = 0
for name, av, bv in CASES:
    base_a = rct.align_up(addr)
    base_b = rct.align_up(base_a + M * K)
    base_c = rct.align_up(base_b + K * N)
    addr = base_c + M * N * 4
    for i in range(M * K):
        mem[base_a + i] = av & 0xFF
    for i in range(N * K):
        mem[base_b + i] = bv & 0xFF
    c = av * bv * K
    expect_list.append((base_c, c))
    cmds.append((M, N, K, base_a, base_b, base_c))
    print(f"{name}: 기대 C = {av}*{bv}*{K} = {c}")

expect = list(mem)
for base_c, c in expect_list:
    w = c & 0xFFFFFFFF
    for e in range(M * N):
        for b in range(4):
            expect[base_c + e * 4 + b] = (w >> (8 * b)) & 0xFF

rct.BUILD.mkdir(exist_ok=True)
rct.write_bytes(rct.BUILD / "mem_init.hex", mem)
rct.write_bytes(rct.BUILD / "mem_expect.hex", expect)
rct.write_cmds(rct.BUILD / "cmds.hex", cmds)

ok, out = rct.compile_tb(4, 4, 1, 1, 0)
if not ok:
    sys.exit(out)
ok, out = rct.run_sim(1)
print("\n".join(l for l in out.splitlines() if "readmemh" not in l))
print("결과:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
