# GEMM Cycle Lab

`edge_feeder`, `load_seq`, `gemm_core`를 현재 작업 폴더의 RTL 기준으로 공부하는 한국어 사이클 탐색기입니다.

## 바로 열기

`dist/index.html`을 브라우저에서 열면 됩니다. 설치, 빌드, 서버, 인터넷 연결 없이 동작합니다. 배포 주소와 검증 결과는 저장소 최상위의 `GEMM_LAB_DELIVERY.md`에 기록합니다.

1. **2×2 · 손 계산** 예제를 선택합니다.
2. **edge_feeder**에서 COMPUTE t=0부터 다음 버튼으로 이동합니다. 이번 읽기 주소와 현재 PE 입력의 1사이클 차이를 봅니다.
3. **load_seq**에서 요청/응답 포인터와 bank 쓰기를 비교합니다.
4. **gemm_core**에서 LOAD부터 결과 C 저장까지 전체 타일을 따라갑니다.

슬라이더, 상태 구간 클릭, ←/→ 키, 자동 재생으로 모든 에지를 탐색할 수 있습니다. CSV와 JSON은 전체 trace를 내보냅니다. 설정을 바꾸거나 INT8 행렬을 직접 입력할 수 있습니다. 차원을 변경할 때 기존 행렬도 바꾸거나 입력란을 비워 자동 예제를 생성하세요.

**한눈에 보기** 버튼을 누르면 설명을 접고 현재 사이클의 PE·전송·결과를 함께 표시합니다. gemm_core에는 A/B bank도 PE와 나란히 표시합니다. **설명까지 보기**로 돌아오면 상세 신호표, 학습 내용과 실제 RTL을 볼 수 있습니다. 별도 학습 가이드는 `dist/guide.html`입니다.

gemm_core의 bank 그림은 LOAD 응답으로 쓰는 칸을 주황색, COMPUTE에서 이번에 읽는 칸을 파란색으로 강조합니다. 각 bank 아래의 초록색 표시는 현재 경계 PE가 소비하는 유효 입력입니다. 파란 읽기 주소와 현재 PE 입력 사이에는 bank 읽기의 1사이클 차이가 있습니다. 그림의 내용은 해당 에지 반영 후 값이며, 사용하는 K개 칸만 보여줍니다.

메모리 전송 표의 req는 요청 주소, rsp는 실제 응답 데이터와 bank 목적지, store는 저장 주소와 INT32 값을 표시합니다. 응답은 byte 0부터 signed INT8로 읽으며 cnt 밖의 바이트는 흐리게 취소선으로 표시합니다. valid=0인 채널은 요청·응답·쓰기 없음으로 표시하고, COMPUTE에서는 외부 메모리 대신 bank와 PE를 사용하는 중임을 안내합니다. ready=0이어도 valid=1이면 대기 중인 주소·값을 표시합니다.

## 시간 기준

- state, t, 주소, valid, 데이터, PE 입력: 상승 에지 **직전**
- bank 내용, PE `after`, 결과 C: 해당 에지 **반영 후**
- 현재 bank 주소로 읽은 값과 feeder valid는 다음 에지에서 PE가 소비합니다.

브라우저는 JavaScript로 RTL의 동기식 레지스터 동작을 재현합니다. 브라우저에서 Verilog를 직접 실행하는 방식은 아닙니다. Icarus와 비교하는 별도 검증 스크립트를 제공합니다.

## 검증 / 소스 갱신

저장소 최상위 폴더에서 실행합니다.

```powershell
python sites/gemm-cycle-lab/tests/validate_rtl.py
python sites/gemm-cycle-lab/scripts/update_sources.py
node sites/gemm-cycle-lab/tests/model_sweep.js
```

첫 명령은 Python, Icarus Verilog, Node.js가 필요합니다. Node가 PATH에 없으면 현재 Cursor 번들 경로를 확인하며 `--node`로 직접 지정할 수도 있습니다. 두 번째 명령은 RTL 6개 스냅샷과 SHA-256, 가이드를 갱신합니다. RTL이 바뀌면 소스 복사만 하지 말고 모델도 검증해야 합니다.

브라우저 검증은 Python Playwright와 Chromium이 있는 환경에서 `python sites/gemm-cycle-lab/tests/browser_qa.py`로 실행합니다. 결과는 `tests/browser-qa-report.json`, 화면 캡처는 Git에서 제외한 `tests/screenshots/`에 저장합니다.

gemm_core bank 그림의 별도 검증은 `python sites/gemm-cycle-lab/tests/browser_bank_qa.py`로 실행합니다. LOAD 쓰기, COMPUTE 읽기와 현재 PE 입력, tail mask, 경계 lane, STORE 동안 유지되는 bank 내용을 확인하며 결과는 `tests/bank-qa-report.json`에 저장합니다.

UI는 배열 1~4, M/N 1~8, K 1~16, W 1/2/4/8, L 1~8 범위로 제한합니다. 현재 RTL K_MAX=64와 구별하세요. 모든 유효 타일을 순차 실행하며 단계 중첩은 없습니다. ready 정지는 결정적인 패턴을 사용하여 재현 가능합니다.

기존 RTL, testbench, 사용자의 수정 파일은 변경하지 않았습니다. 미완성 초안 `RTL/zz_bank.v`는 검증 소스 목록에 포함하지 않습니다.
