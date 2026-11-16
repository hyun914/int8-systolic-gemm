# GEMM Cycle Lab 작업 완료

2026-11-14 (한국 시간) 기준. Claude artifact 연결 기능이 제공되지 않아 기존 artifact에 접근하거나 수정하지 않았으며, 요청에 따라 모듈별 사이클 탐색 사이트를 새로 만들었다.

## 열기

- **게시 완료 · 소유자 개인용:** https://npu-gemm-cycle-lab-20261114.remarkablegardenia2.chatgpt.site
- **오프라인:** [sites/gemm-cycle-lab/dist/index.html](sites/gemm-cycle-lab/dist/index.html)을 브라우저에서 열기
- **학습 가이드:** [guide.html](sites/gemm-cycle-lab/dist/guide.html) / [Markdown](sites/gemm-cycle-lab/LEARNING_GUIDE.md)
- **실행·검증 안내:** [README](sites/gemm-cycle-lab/README.md)

별도 설치나 서버 없이 로컬에서 실행된다. 사이트는 개인용 접근 권한으로 게시했다.

## 완성한 내용

### edge_feeder

lane과 bank의 관계, `k=t−i`, skew의 필요성, in_range의 네 조건, 16비트 unsigned underflow, 무효 주소 0과 valid의 구별, bank와 valid의 1사이클 지연, PE(r,c)에서 `t=k+r+c+1`에 같은 k가 만나는 이유를 설명한다. 각 lane의 현재 주소·유효성·PE가 현재 소비하는 값·다음 bank 출력이 함께 표시된다.

### load_seq

A 행을 먼저, B 열을 다음으로 읽는 beat 순서, phase/lane/k/cnt/addr/finished, init 우선순위, handshake 때만 step 진행, K가 W 배수가 아닐 때 tail mask, B의 전치 메모리 배치를 설명한다. 요청용·응답용 seq를 나란히 보며, 메모리 지연과 ready 정지 때문에 서로 다른 위치를 가리키는 과정을 확인할 수 있다. 전체 beat 순서표와 bank 쓰기도 연결된다.

### gemm_core

IDLE→SETUP→LOAD→COMPUTE→STORE→DONE 전체 경로, 타일 순서, 유효 행·열, A/B/C 주소, signed INT8 곱셈·INT32 누산, PE별 MAC과 이전/이후 acc, 결과 C 저장, 상태별 사이클 식을 정리했다. 경계 타일도 COMPUTE는 전체 배열 크기만큼 기다리는 현재 RTL 동작을 따른다.

### 공통 기능

- 매 사이클 이전/다음, 슬라이더, 상태 구간 이동, 키보드 ←/→, 자동 재생·속도
- **한눈에 보기:** PE와 현재 전송·결과 또는 lane/seq를 한 화면에 모아 표시
- **설명까지 보기:** 자세한 신호표·bank·학습 설명·실제 RTL 소스
- 예제 5개: 2×2 손 계산, 4×4 전파, 경계 타일 K5/W4, 응답 지연·ready 대기, 음수 입력
- 배열·행렬·읽기 폭·지연·대기 설정, INT8 행렬 JSON 직접 입력
- 전체 trace CSV/JSON 다운로드
- RTL 6개 스냅샷, 줄 번호·핵심 줄 강조, 원본 SHA-256 manifest
- 별도 HTML 학습 가이드와 재생성 스크립트

## 검증 결과

1. `tests/validate_rtl.py`: 실제 Icarus Verilog RTL과 **6개 시나리오, 395개 상승 에지** 대조 통과. FSM, t, 타일, 요청·응답, STORE, 모든 PE 누산과 유효 bank 출력 확인.
2. `tests/model_sweep.js`: **144개 구성**에서 signed 데이터, 경계 타일, 폭·지연·ready 정지, 최종 C·MAC 수·사이클 수·handshake 유지 검증 통과.
3. `tests/browser_qa.py`: **120개 화면 조합**(3모듈×5예제×4폭×일반/집중 보기) 통과. 화면 폭 1440/1024/390/320에서 JavaScript 오류·문서 가로 넘침·주요 카드 잘림 없음. 조작, 입력 오류 처리, 소스·설명, 내려받기 확인.
4. INT8 최댓값 127, K16의 6자리 누산값을 일반/집중 보기에서 추가 확인. 모바일 가이드도 확인.

브라우저는 Verilog 엔진이 아니라 RTL의 에지·레지스터 갱신 순서를 재현한 JavaScript 모델이다. 실제 RTL 대조 검증은 별도 Icarus 스크립트로 수행했다. 모델 자체 검증 표시는 전체 RTL 파라미터 공간에 대한 검증을 뜻하지 않는다.

bank 메모리의 미정 값은 `—`로 표시한다. 사용하지 않는 무효 데이터의 실제 비트 패턴보다 valid와 유효 연산을 기준으로 읽는다. 큰 표·PE 배열은 작은 화면에서 영역 안에서 가로 스크롤된다.

## 소스와 게시 기록

- 소스 폴더: `sites/gemm-cycle-lab/`
- 게시 소스 commit: `8b975192f1593b01f8e78ee58f23f30db4df340d`
- Sites project: `appgprj_6af833b0e0f481919e6b577ca82cc9f4`
- Deployment: `appgdep_6af836ae7d3481919b3b131667c16d00`
- 게시 도구 최종 상태: `succeeded`

기존 RTL·testbench 및 작업 시작 전 수정 사항은 변경하지 않았다. 미완성 `RTL/zz_bank.v`는 검증 대상에서 제외했다. 사이트 소스는 별도 Git 저장소로 게시했으며 기존 프로젝트의 변경 사항을 커밋하지 않았다.

## 추가 업데이트: gemm_core bank 그림

2026-11-14 22:48 한국 시간에 같은 개인용 사이트로 업데이트를 게시했다.

- 일반 gemm_core 화면은 PE 바로 앞에 A/B bank 그림을 표시한다.
- 한눈에 보기에서는 A/B bank → PE → 메모리 전송·C 결과를 나란히 배치한다. 작은 화면은 순서대로 배치하고 큰 bank는 영역 안에서 스크롤한다.
- 주황색 칸은 이번 에지의 LOAD 응답 쓰기, 파란색 칸은 COMPUTE의 이번 읽기 주소다.
- 각 bank 아래에서 현재 경계 PE 입력의 valid, k, 값을 확인한다. 초록색은 현재 유효 입력이며 이번 읽기 주소와 1사이클 차이를 구분한다.
- A 행 bank와 왼쪽 PE, B 열 bank와 위쪽 PE의 대응을 표시한다. 경계 lane은 흐리게 표시한다.
- bank 내용은 해당 에지 반영 후 값이며, 물리 깊이 64 중 사용 중인 K개 칸을 보여준다.

검증: `tests/browser_bank_qa.py`의 120개 화면·단계 조합에서 모든 bank 값, 읽기·쓰기 강조와 현재 PE 입력을 trace와 대조했다. 첫/마지막 응답, COMPUTE t0/t1 지연, W4/K5 tail 1칸, 경계 lane, STORE 내용 유지 확인을 통과했다. 기존 `tests/browser_qa.py` 120개 화면 회귀 검증도 통과했다. JavaScript 오류·문서 가로 넘침·주요 라벨 겹침 없음.

- 최신 게시 소스 commit: `950bd40efd088e3d51b5cd7533c77aff274a005b`
- 최신 Deployment: `appgdep_6af8668a83848191be628bdf0998402b`
- 게시 최종 상태: `succeeded`
- 주소: https://npu-gemm-cycle-lab-20261114.remarkablegardenia2.chatgpt.site

시뮬레이션 모델과 RTL은 이번 업데이트에서 변경하지 않았다.

## 추가 업데이트: 메모리 핸드셰이크 주소·데이터 표시

2026-11-14 22:59 한국 시간에 같은 사이트로 게시 완료했다. 기존 표는 req 주소와 store 주소·값은 표시했지만 rsp는 bank 목적지만 보여 실제 응답 데이터가 누락되어 있었다. COMPUTE의 비활성 채널도 모두 `—`로 보여 누락과 구분하기 어려웠다.

- 일반/한눈에 보기에서 같은 표시 함수를 사용한다. req는 주소, rsp는 실제 INT8 응답 바이트와 bank 목적지, store는 주소와 INT32 값을 보여준다.
- valid=0이면 요청 없음/응답 없음/쓰기 없음으로 표시한다. COMPUTE는 외부 메모리 대신 bank→PE 연산 중임을 안내한다.
- ready 대기 중에도 valid=1인 주소·값을 유지해 표시한다. 응답은 byte 0부터 표시하고 cnt 밖 바이트는 취소선으로 구분한다.
- 표의 마지막 칸에 줄바꿈을 허용해 좁은 집중 화면에서도 값이 가려지지 않게 했다.
- `tests/browser_handshake_qa.py`: 120개 화면·단계 조합과 기본 주소·응답·저장 값, 0·음수, ready 대기, W4/W8 tail 검증 통과. 기존 브라우저 회귀 120개 조합도 통과했다.
- 최신 게시 commit: `097884e9dcf7529154734ab85f8ec80dd868d871`
- 최신 Deployment: `appgdep_6af869336cd481919d4464e25e91146c` (`succeeded`)

RTL과 시뮬레이션 모델은 변경하지 않았다.
