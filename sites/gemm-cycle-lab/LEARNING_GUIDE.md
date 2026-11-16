# GEMM Cycle Lab 학습 가이드

기준은 2026-11-14 작업 폴더의 `RTL/edge_feeder.v`, `load_seq.v`, `gemm_core.v`, `bank_buffer.v`, `PE.v`, `systolic_array.v`이다. 기존 RTL은 변경하지 않는다. 브라우저 모델은 학습을 위한 재현이며, RTL 시뮬레이터 자체가 아니다.

## 사이트에서 바로 시작하기

1. 위쪽 **실행 예제**에서 2×2 손 계산 예제를 선택한다. **읽는 방법**을 열면 에지 직전 신호와 에지 직후 결과의 차이를 볼 수 있다.
2. 왼쪽 **edge_feeder**를 누르면 COMPUTE 시작으로 이동한다. **다음 사이클 →** 또는 오른쪽 방향키로 t=0,1,2를 비교한다. 현재 요청 주소와 현재 valid·데이터를 따로 읽는다.
3. **load_seq**를 누르면 LOAD 시작으로 이동한다. 두 순서표의 phase·lane·k·주소와 req/rsp fire를 본다. 응답 지연·ready 대기 예제를 고르면 요청 수락과 응답 도착 시점이 분리되는 것을 확인할 수 있다.
4. **gemm_core**에서 처음으로 버튼 **↤**을 누르고 **▶ 재생**하거나 타임라인의 상태를 누른다. PE 누산, bank 적재, C 저장을 전체 명령 흐름에서 연결해 본다.
5. 아래 **앞뒤 사이클 비교**의 행이나 슬라이더로 원하는 사이클에 이동한다. 전체 기록은 **CSV ↓**, **전체 trace JSON ↓**으로 저장할 수 있다. **설정 / 입력 행렬 편집**에서는 배열 크기·행렬 크기·W·L·ready 대기와 signed INT8 입력 행렬을 바꿀 수 있다.

세 메뉴는 **동일한 전체 gemm_core 실행 trace를 모듈별 관점으로 보여준다.** edge_feeder와 load_seq 메뉴도 실제 코어의 FSM·다른 모듈과 함께 움직이며, 서로 독립된 단위 테스트를 실행하는 화면은 아니다. 모듈을 바꾸면 해당 모듈의 핵심 단계로 이동한다.

브라우저는 JavaScript로 RTL의 레지스터 갱신을 재현한다. 화면의 모델 자체 검증은 정답 C·MAC 수·사이클 수 등의 일치를 확인한다. **실제 RTL 검증**은 별도로 Icarus Verilog가 원본 RTL을 실행한 결과와 모델 trace를 비교하는 과정이다. 모델 자체 검증 표시만으로 임의의 모든 입력이 실제 RTL과 대조됐다고 해석하지 않는다.

아래의 `RTL/파일.v:줄번호`는 작업 시점 원본 위치다. 배포 사이트에서는 로컬 파일 경로 링크를 사용하는 대신 페이지 아래 **실제 Verilog와 연결하기**의 파일 선택 메뉴에서 같은 파일과 줄번호를 찾는다. 소스는 사이트에 포함되어 있어 로컬 저장소에 접속하지 않아도 읽을 수 있다. 사이트의 외부 메모리 기준 주소는 A=100, B=4096, C=16384이며 아래 예제도 이 값을 사용한다.

## 먼저 알아둘 세 가지 시간

1. **에지 직전**: state, t, 주소, valid, PE 입력을 본다. 이 값으로 이번 상승 에지의 동작이 정해진다.
2. **이번 상승 에지**: bank는 현재 주소를 읽고 feeder는 현재 in_range를 등록한다. PE는 그 에지 직전에 보이던 bank 출력과 valid를 사용한다.
3. **에지 직후**: bank 데이터·valid·PE 누산값·상태가 함께 갱신된다. 이번에 읽은 bank 값은 다음 에지의 PE 연산에 쓰인다.

Verilog의 nonblocking assignment(`<=`) 때문에 같은 에지에서 갱신된 레지스터를 다른 always 블록이 즉시 사용하는 것으로 해석하면 안 된다. 현재 bank 요청과 현재 PE MAC의 k는 서로 다를 수 있다.

## 1. edge_feeder

### 무엇을 하는 모듈인가

A의 각 행과 B의 각 열에 독립 bank가 있다. lane은 해당 bank와 배열 경계 입구를 묶어 부르는 번호다. A lane r은 PE(r,0)로, B lane c는 PE(0,c)로 연결된다. feeder는 데이터를 저장하거나 곱하지 않고 각 bank의 읽기 주소와 valid만 만든다.

현재 COMPUTE 카운터 t에서 lane i의 요청 주소 후보는 `k=t−i`다. `−i` 때문에 lane 0,1,2가 각각 0,1,2사이클 늦게 시작한다. 이 시간 차이를 skew라고 한다.

```text
in_range = active && t >= i && k < K && i < lanes_valid
rd_addr  = in_range ? k : 0
다음 valid_out = 현재 in_range
```

`k`는 16비트 unsigned이므로 t<i이면 음수 대신 큰 양수로 감긴다. `t>=i` 검사가 출발 전 요청을 막는다. 무효 lane도 주소 0을 읽으므로 값이 보일 수 있다. **값이 0인지 또는 주소가 0인지로 유효성을 판단하지 말고 valid를 본다.**

RTL 위치: 주소·범위 조건 (`RTL/edge_feeder.v:29`), valid 레지스터 (`RTL/edge_feeder.v:36`), bank 동기 읽기 (`RTL/bank_buffer.v:35`).

### A와 B가 같은 PE에 만나는 증명

- A[r,k]의 bank 요청: t=k+r → bank 지연 1 → 가로 c홉 → PE(r,c)의 MAC t=k+r+c+1.
- B[k,c]의 bank 요청: t=k+c → bank 지연 1 → 세로 r홉 → 같은 PE의 MAC t=k+r+c+1.

따라서 두 입력의 k가 맞는다. PE는 A/B valid가 둘 다 1일 때만 MAC한다. A/B 전달 레지스터와 valid는 매 에지 한 홉씩 진행한다. PE 전달·MAC (`RTL/PE.v:28`).

### 2×2 예제의 bank 요청과 MAC

```text
A = [1 2]     B = [5 6]     C = [19 22]
    [3 4]         [7 8]         [43 50]
```

표의 t는 **코어의 COMPUTE 카운터**다. `—`는 valid=0이며 숫자 0을 의미하지 않는다. 요청 값은 이 행을 끝내는 에지에서 bank 출력으로 등록되고, 다음 행을 끝내는 에지에서 배열 경계 PE가 사용한다.

| t | 현재 A bank 요청 (lane 0,1) | 현재 B bank 요청 (lane 0,1) | 이번 에지의 MAC | 에지 직후 acc (00,01,10,11) |
|---|---|---|---|---|
| 0 | 1, — | 5, — | 없음: bank 파이프라인 채우기 | 0,0,0,0 |
| 1 | 2, 3 | 7, 6 | 00: 1×5 | 5,0,0,0 |
| 2 | —, 4 | —, 8 | 00: 2×7 / 01: 1×6 / 10: 3×5 | 19,6,15,0 |
| 3 | —, — | —, — | 01: 2×8 / 10: 4×7 / 11: 3×6 | 19,22,43,18 |
| 4 | —, — | —, — | 11: 4×8 | 19,22,43,50 |

오른쪽 아래 PE까지 마지막 값이 이동해야 하므로 요청이 모두 끝났다고 COMPUTE를 즉시 끝내지 않는다. 이 예제는 `t_last=2+2+2−2=4`, t=0…4의 5사이클이다. 배열에 bank 없이 직접 주입하는 README의 t=0 MAC 예제는 이 표보다 1사이클 이르다.

## 2. load_seq

### beat, lane, k

W는 메모리에서 한 번에 받는 바이트 수다. 한 beat는 **bank 하나의** k…k+cnt−1 칸으로 들어간다. 출력 phase_b는 A/B 선택, lane은 해당 타일 안 bank 번호, k는 첫 칸, cnt는 유효 바이트 수, addr는 외부 메모리 첫 바이트 주소다.

진행 순서는 A의 lane 0…rv−1을 다 읽고 B의 lane 0…cv−1을 읽는다. 각 lane 안에서는 k=0,W,2W,…이다. A는 행마다, B는 열마다 K바이트가 메모리에 연속으로 있다.

```text
k_left = K − k
cnt = min(W, k_left)
```

상승 에지의 우선순위는 reset → init → step&&!finished다. init은 A lane0,k0,addr=a_start,finished=0을 설정한다. step이 0이면 레지스터를 유지한다.

| 현재 beat의 조건 | 다음 상태 |
|---|---|
| k_left>W | 같은 lane, k+=W, addr+=W |
| lane 마지막 beat지만 다음 lane 존재 | k=0, lane+=1, addr+=k_left |
| 마지막 A lane의 마지막 beat | phase_b=1, lane=k=0, addr=b_start |
| 마지막 B lane의 마지막 beat | finished=1, 나머지는 마지막 beat 값 유지 |

RTL 위치: cnt와 종료 조건 (`RTL/load_seq.v:37`), 우선순위와 상태 갱신 (`RTL/load_seq.v:43`).

### B의 메모리 전치 배치

논리 B는 K×N 행렬이다. 메모리에는 `B[k,j] → base_b+j×K+k`로 저장한다. 즉 열 j의 K개 값이 연속이다. 예제의 B 메모리는 `[5,7,6,8]`이며 일반 row-major `[5,6,7,8]`와 다르다. A bank r에는 A[i0+r,:], B bank c에는 B[:,j0+c]가 담긴다.

### 2×2, K=2, W=1 순서표

base_a=100, base_b=4096일 때 다음은 **전송이 성립하는 순번**이다. ready 정지가 있으면 같은 항목에서 여러 사이클 머물 수 있다.

| 순번 | phase_b | lane | k | cnt | addr | 데이터 | 목적지 |
|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 0 | 1 | 100 | 1 | A bank0[0] |
| 1 | 0 | 0 | 1 | 1 | 101 | 2 | A bank0[1] |
| 2 | 0 | 1 | 0 | 1 | 102 | 3 | A bank1[0] |
| 3 | 0 | 1 | 1 | 1 | 103 | 4 | A bank1[1] |
| 4 | 1 | 0 | 0 | 1 | 4096 | 5 | B bank0[0] |
| 5 | 1 | 0 | 1 | 1 | 4097 | 7 | B bank0[1] |
| 6 | 1 | 1 | 0 | 1 | 4098 | 6 | B bank1[0] |
| 7 | 1 | 1 | 1 | 1 | 4099 | 8 | B bank1[1] |

마지막 beat를 처리하면 finished=1이 된다. finished 이후에도 addr·lane·k는 마지막 beat 값을 유지하므로, 실제 전송 여부는 finished와 valid로 판단한다.

### 요청과 응답을 따로 세는 이유

코어는 같은 load_seq를 두 개 사용한다. 요청 쪽 step은 `req_fire=rd_req_valid&&rd_req_ready`, 응답 쪽 step은 `rsp_fire=(state==LOAD)&&rd_rsp_valid`다. 요청과 응답은 같은 사이클에 움직일 필요가 없다. 먼저 보낸 요청이 먼저 응답한다는 전제 아래 n번째 응답의 목적지가 n번째 순서표와 일치한다.

메모리 지연은 요청과 응답 순서표 사이의 거리로 나타난다. 요청 순서표가 끝나도 미도착 응답이 남아 있으면 LOAD를 계속한다. 순서가 뒤바뀌는 메모리 응답에는 이 구조만으로 대응할 수 없다. 요청 순서표 (`RTL/gemm_core.v:88`), 응답 순서표 (`RTL/gemm_core.v:114`).

### K=5, W=4인 부분 beat

각 lane은 (k=0,cnt=4), (k=4,cnt=1) 두 beat를 읽는다. 두 번째 응답의 W바이트 중 최하위 바이트만 유효하다. `wr_mask=4'b0001`이고 bank의 k=4 한 칸만 쓴다. 다음 lane의 시작 주소는 마지막 주소+1이며 +4가 아니다. 메모리가 반환한 나머지 3바이트를 다음 lane에 넣지 않는다.

`rsp_word=floor(k/W)`, mask 비트 j가 1이면 `rd_rsp_data[j*8+:8]`을 해당 word의 바이트 j에 쓴다. 응답 목적지·mask (`RTL/gemm_core.v:143`), bank word 쓰기 (`RTL/bank_buffer.v:35`).

## 3. gemm_core 전체 동작

### 명령과 하드웨어 크기

M,N,K는 명령마다 바뀌는 행렬 크기이고 ROWS,COLS는 PE 배열의 고정 크기다. 결과 C는 M×N이고 각 원소는 K개의 곱을 더한다. K≤K_MAX이며 K 방향 분할은 하지 않는다. 입력은 signed INT8, 곱은 signed 16비트, 누산 및 출력은 signed INT32다. 음수 곱은 상위 16비트를 부호 비트로 채워 32비트로 확장한다.

### 타일과 주소

```text
rv = min(ROWS, M−i0)
cv = min(COLS, N−j0)
A 시작 = base_a + i0×K
B 시작 = base_b + j0×K
C 시작 = base_c + (i0×N+j0)×4
```

타일 내부 PE(r,c)의 결과는 전체 C[i0+r,j0+c]다. 유효한 PE는 r<rv이고 c<cv인 곳이다. 경계 밖 lane은 valid=0이므로 무효 PE는 MAC하지 않는다. 마지막 타일도 COMPUTE는 전체 ROWS,COLS 기준으로 기다린다. 타일 크기·주소 (`RTL/gemm_core.v:76`).

### 상태별 할 일

| 상태 | 하는 일 | 종료 조건 |
|---|---|---|
| IDLE | start를 기다리며 명령 저장 | start=1 |
| SETUP | 두 seq 초기화, 모든 PE clear | 1사이클 뒤 |
| LOAD | 요청을 보내고 순서대로 돌아온 응답을 bank에 저장 | 이미 등록된 rsp_finished=1 |
| COMPUTE | t에 따라 bank를 읽고 PE가 곱·누산 | t==K+ROWS+COLS−2인 에지 |
| STORE | 유효 C 원소를 행 우선으로 메모리에 저장 | 마지막 쓰기 valid&&ready |
| DONE | done=1, busy=1 | 1사이클 뒤 IDLE |

각 타일에서 단계들이 순차 실행된다. 다음 타일의 LOAD와 현재 타일의 COMPUTE는 겹치지 않는다. 저장을 마치면 오른쪽 타일(j0+=COLS), 오른쪽 끝에서는 아래 타일 행(j0=0,i0+=ROWS)으로 진행한다. 각 타일마다 A/B를 다시 읽는다. FSM (`RTL/gemm_core.v:257`), STORE 및 다음 타일 (`RTL/gemm_core.v:293`).

### 2×2 예제의 전체 사이클

조건: ROWS=COLS=M=N=K=2, W=1, 응답 지연 L=1, 모든 ready=1, base_a=100, base_b=4096, base_c=16384. 사이클 번호는 **명령 수락 직전 IDLE을 0**으로 정한다. 각 행은 에지 직전 상태와 그 행을 끝내는 에지의 동작이다.

| 사이클 | 에지 직전 상태 | 이번 에지의 동작 |
|---|---|---|
| 0 | IDLE | start=1: 명령 저장, SETUP으로 |
| 1 | SETUP | PE clear, 두 load_seq init, LOAD로 |
| 2 | LOAD | 요청 #0(A00) 수락 |
| 3 | LOAD | 요청 #1 수락 + 응답 #0을 A bank0[0]에 저장 |
| 4 | LOAD | 요청 #2 수락 + 응답 #1 저장 |
| 5 | LOAD | 요청 #3 수락 + 응답 #2 저장 |
| 6 | LOAD | 요청 #4 수락 + 응답 #3 저장 |
| 7 | LOAD | 요청 #5 수락 + 응답 #4 저장 |
| 8 | LOAD | 요청 #6 수락 + 응답 #5 저장 |
| 9 | LOAD | 마지막 요청 #7 수락 + 응답 #6 저장, req_finished←1 |
| 10 | LOAD | 마지막 응답 #7 저장, rsp_finished←1. FSM은 이전 0을 봄 |
| 11 | LOAD | rsp_finished=1을 보고 t←0, COMPUTE로 |
| 12 | COMPUTE t=0 | 첫 bank 읽기·valid 등록. 아직 MAC 없음 |
| 13 | COMPUTE t=1 | PE00: 1×5 |
| 14 | COMPUTE t=2 | PE00: 2×7 / PE01: 1×6 / PE10: 3×5 |
| 15 | COMPUTE t=3 | PE01: 2×8 / PE10: 4×7 / PE11: 3×6 |
| 16 | COMPUTE t=4 | PE11: 4×8. 모든 acc 최종값, STORE로 |
| 17 | STORE | 주소 16384에 C00=19 저장 |
| 18 | STORE | 주소 16388에 C01=22 저장 |
| 19 | STORE | 주소 16392에 C10=43 저장 |
| 20 | STORE | 주소 16396에 C11=50 저장, DONE으로 |
| 21 | DONE | done=1, busy=1. 에지 후 IDLE로 |
| 22 | IDLE | busy=0, done=0 |

출력 저장은 한 번에 INT32 하나다. 메모리 바이트는 little-endian이므로 19의 저장 바이트는 주소 16384부터 `[0x13,0x00,0x00,0x00]`이다. 다음 행의 시작은 N×4=8바이트 간격이다.

### 사이클 수를 검산하는 법

ready 정지가 없고 고정 응답 지연 L일 때:

```text
T_setup   = 1
T_load    = (rv+cv)×ceil(K/W) + L + 1
T_compute = K+ROWS+COLS−1
T_store   = rv×cv
T_done    = 1 (명령당 한 번)
T_busy    = 모든 타일의 (setup+load+compute+store) 합 + done
```

예제는 `1+((2+2)×2+1+1)+5+4+1=21` busy사이클이다. LOAD의 +L은 마지막 응답 대기, +1은 마지막 응답으로 바뀐 finished를 FSM이 다음 사이클에 확인하는 시간이다. COMPUTE의 +1은 bank 읽기 지연이다.

ready=0이면 요청·쓰기 포인터는 유지되며 실제 전송 시점이 늦어진다. 사이트에서 정지 시나리오를 선택해 req_fire와 wr_fire가 0인 동안 주소·데이터가 유지되는지 본다. 기준식은 ready 정지가 없는 경우이므로 정지 시에는 실제 trace 길이와 함께 확인한다.

## 4. 추천 학습 순서

1. 2×2 예제에서 edge_feeder의 t=0→1→2를 한 에지씩 움직인다. 현재 주소·in_range와 현재 bank 출력·valid가 같은 요청인지 구분한다.
2. PE00을 고르고 0→5→19 누산을 확인한다. 이어 PE11의 마지막 18→50이 왜 늦는지 A/B 이동 경로를 본다.
3. load_seq에서 요청·응답 순서표를 나란히 본다. 지연을 바꿔도 주소 순서가 같고 도착 시점만 달라지는지 확인한다.
4. W=4,K=5 사례에서 cnt=1인 마지막 beat와 mask를 확인한다.
5. 경계 타일 사례에서 유효 lane, STORE 원소 수, 고정 COMPUTE 길이를 비교한다.
6. gemm_core의 첫 LOAD부터 마지막 STORE까지 따라가며 C의 전체 좌표·바이트 주소가 어떻게 정해지는지 확인한다.

## 5. 해석할 때의 범위

- reset은 동기식 active-low다. rst_n을 낮춘 뒤 상승 에지가 있어야 레지스터가 초기화된다.
- feeder의 valid는 reset되지만 bank 메모리 전체는 reset되지 않는다. LOAD에서 받은 실제 데이터와 valid로 의미를 판별한다.
- 유효 명령은 M,N,K 양수이고 K≤64인 범위를 전제로 한다. RTL이 잘못된 명령을 자동 거부하는 것은 아니다.
- 현재 bank 구조의 W는 K_MAX를 나누는 2의 거듭제곱으로 설정한다.
- `RTL/zz_bank.v`는 미완성 초안이며 `bank_buffer` 이름도 중복된다. 기준 구현은 `RTL/bank_buffer.v`이고 시뮬레이션에 `RTL/*.v` 와일드카드 대신 필요한 소스만 지정한다.
- Claude artifact 연결 도구가 제공되지 않아 기존 artifact를 읽거나 수정하지 않았다. 사이트와 이 가이드는 현재 RTL에서 독립적으로 작성한 자료다.
