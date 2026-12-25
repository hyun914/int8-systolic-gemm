"""
requantize 검증.

1. Python 정답 함수: 경계조건과 잘못된 입력
2. RTL/requant.v: 같은 경계조건과 랜덤 값을 정답 함수와 비교 (tb/tb_requant.v)

실행:
  python scripts/run_requant_tests.py
"""
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model"))

from requant_reference import requantize  # noqa: E402

BUILD = ROOT / "build"
NUM_RANDOM = 20000

INT32_MAX = 2**31 - 1
INT32_MIN = -(2**31)

# (acc, mult, shift, 기대값)
CASES = [
    # 기본값
    (0,         1, 13,    0),
    (100,       3,  2,   75),   # 100 * 3/4
    (-1040384,  1, 13, -127),
    (1032256,   1, 13,  126),

    # 반올림: 절반 직전, 절반, 음수 절반
    (9,         1,  2,    2),   #  2.25
    (10,        1,  2,    3),   #  2.5
    (-10,       1,  2,   -2),   # -2.5
    (-11,       1,  2,   -3),   # -2.75

    # shift = 0
    (-5,        1,  0,   -5),

    # clamp 직전과 직후
    (127,       1,  0,  127),
    (128,       1,  0,  127),
    (-128,      1,  0, -128),
    (-129,      1,  0, -128),

    # 입력이 가장 클 때
    (INT32_MAX, 32767,  0,  127),
    (INT32_MIN, 32767,  0, -128),
    (INT32_MAX, 1,     31,    1),
    (INT32_MIN, 1,     31,   -1),
]

# 에러가 나야 하는 입력 (acc, mult, shift)
BAD_INPUTS = [
    (INT32_MAX + 1, 1,      0),
    (INT32_MIN - 1, 1,      0),
    (0,             0,      0),
    (0,             2**15,  0),
    (0,             1,     -1),
    (0,             1,     32),
]


def test_python():
    """정답 함수가 손으로 정한 기대값과 같은지 확인한다."""
    failed = 0
    for acc, mult, shift, expected in CASES:
        result = requantize(acc, mult, shift)
        if result != expected:
            failed += 1
            print(f"FAIL acc={acc} mult={mult} shift={shift}: {result}, 기대값 {expected}")

    for acc, mult, shift in BAD_INPUTS:
        try:
            requantize(acc, mult, shift)
        except ValueError:
            continue
        failed += 1
        print(f"FAIL acc={acc} mult={mult} shift={shift}: 에러가 나야 하는데 통과함")

    total = len(CASES) + len(BAD_INPUTS)
    print(f"Python: {total - failed}/{total} passed")
    return failed == 0


def make_vectors():
    """경계조건 + 랜덤 입력. 랜덤의 70%는 결과가 INT8 범위 근처가 되게 고른다."""
    vectors = [case[:3] for case in CASES]
    rng = random.Random(1)
    for _ in range(NUM_RANDOM):
        shift = rng.randint(0, 31)
        mult = rng.randint(1, 2**15 - 1)
        if rng.random() < 0.7:
            acc = int(rng.uniform(-140, 140) * 2**shift / mult)
            acc = max(INT32_MIN, min(INT32_MAX, acc))
        else:
            acc = rng.randint(INT32_MIN, INT32_MAX)
        vectors.append((acc, mult, shift))
    return vectors


def test_rtl():
    """벡터를 hex로 저장하고 TB로 RTL과 비교한다. 한 줄 = acc(32) mult(16) shift(8) 정답(8)."""
    vectors = make_vectors()
    BUILD.mkdir(exist_ok=True)
    with open(BUILD / "requant_vec.hex", "w") as f:
        for acc, mult, shift in vectors:
            q = requantize(acc, mult, shift)
            f.write(f"{acc & 0xFFFFFFFF:08x}{mult:04x}{shift:02x}{q & 0xFF:02x}\n")

    sim = BUILD / "sim_tb_requant"
    cmd = ["iverilog", "-g2005", "-Wall", f"-Ptb_requant.NUM={len(vectors)}",
           "-o", str(sim), "tb/tb_requant.v", "RTL/requant.v"]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        print("RTL: 컴파일 실패\n" + r.stdout + r.stderr)
        return False
    r = subprocess.run(["vvp", "-n", str(sim)], cwd=ROOT, capture_output=True, text=True)
    output = r.stdout + r.stderr
    print("RTL:", output.strip())
    return "PASS:" in output and "FAIL" not in output and "FATAL" not in output


if __name__ == "__main__":
    ok_python = test_python()
    ok_rtl = test_rtl()
    sys.exit(0 if ok_python and ok_rtl else 1)
