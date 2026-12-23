# after COMPUTE, We need requantization for re-input stage



def requantize(acc, mult, shift):
    if not -(2**31) <= acc < 2**31:
        raise ValueError("acc가 INT32 범위를 벗어남")
    if not 1 <= mult < 2**15:
        raise ValueError("mult는 1 이상 2^15 미만이어야 함")
    if not 0 <= shift <= 31:
        raise ValueError("shift는 0 이상 31 이하여야 함")



# IN32 값에 scale을 곱해서 INT8 크기로 줄이는 것
# ex) acc=255 에 0.3 곱

# 1. product = acc * mult : 0.3을 비슷한 정수로 바꿈 (분모는 2의 지수. 77/256)
#   이 때, 분자 77이 mult에 해당.
#   acc*mult = 255*77 = 19635

# 2. >> shift : 나누기
#   이제 분모(256, 2의 지수)로 나누어야 한다. 256 = 2^8이므로 shift 값은 8

# 3. rounding: 반올림
#   19635/256 = 76.7 -> shift는 소수점 아래를 그냥 버리기 때문에 76이 나옴
#   우리는 77로, 좀 더 정확도를 높히고 싶음. 0.5를 더하고 소수점을 버리면 반올림 매커니즘 구현 가능

# 4. max(-128, min(127, scaled)): 자르기

    product     = acc * mult                                   # scale's mul part
    rounding    = (1 << (shift - 1)) if shift > 0 else 0       # 
    scaled      = (product + rounding) >> shift                # 사실상 버림 (4로 나누고 나머지 버림)
    return max(-128, min(127, scaled)) 