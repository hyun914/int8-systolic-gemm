"""requantization 정답 함수: INT32 누산값에 scale = mult / 2^shift를 곱해 INT8로 줄인다."""


def requantize(acc, mult, shift):
    if not -(2**31) <= acc < 2**31:
        raise ValueError("acc가 INT32 범위를 벗어남")
    if not 1 <= mult < 2**15:
        raise ValueError("mult는 1 이상 2^15 미만이어야 함")
    if not 0 <= shift <= 31:
        raise ValueError("shift는 0 이상 31 이하여야 함")

    product = acc * mult
    rounding = (1 << (shift - 1)) if shift > 0 else 0   # 2^shift의 절반을 더해 반올림한다
    scaled = (product + rounding) >> shift
    return max(-128, min(127, scaled))
