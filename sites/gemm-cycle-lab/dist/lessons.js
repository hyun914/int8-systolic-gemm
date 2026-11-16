/* Korean learning notes grounded in the workspace RTL, 2026-11-14. */
globalThis.GemmLessons = {
  edge: {
    title: "edge_feeder · 같은 k끼리 만나게 하는 출발표",
    summary: "데이터를 계산하거나 저장하는 모듈이 아닙니다. 각 A 행·B 열의 bank 읽기 주소와 valid를 만들어, 같은 k의 두 값이 같은 PE에 동시에 도착하도록 출발 시간을 맞춥니다.",
    steps: [
      {title: "1. lane은 데이터가 들어오는 입구", body: "A 쪽 lane r은 배열의 r행 왼쪽 입구, B 쪽 lane c는 c열 위쪽 입구입니다. 각 lane에는 독립 bank가 하나씩 있습니다. A는 PE를 지날 때 오른쪽으로, B는 아래로 한 사이클씩 이동합니다."},
      {title: "2. 주소는 k = t − i", body: "COMPUTE 카운터 t를 모든 lane이 공유합니다. lane i는 i사이클 늦게 출발합니다. t=0에는 lane 0만 k=0, t=1에는 lane 0이 k=1이고 lane 1이 k=0입니다. 그래서 별도 지연 레지스터 줄 없이도 skew가 만들어집니다."},
      {title: "3. 주소와 유효성은 별개", body: "in_range = active && t≥i && k<K && i<lanes_valid입니다. 출발 전·K 종료 후·경계 타일 밖 lane은 무효입니다. 무효일 때도 rd_addr는 0이므로 bank의 0번 값이 나올 수 있지만, valid=0인 값은 MAC에 쓰지 않습니다."},
      {title: "4. bank 데이터와 valid를 함께 1사이클 지연", body: "현재 t의 주소는 조합 논리로 즉시 bank에 전달됩니다. 상승 에지에서 bank rdata와 feeder valid_q가 동시에 갱신됩니다. 같은 에지의 PE는 갱신 전 값을 읽으므로, 현재 요청한 데이터로 MAC하는 시점은 다음 상승 에지입니다. t=0의 첫 요청은 t=1의 PE MAC에 사용됩니다."},
      {title: "5. PE(r,c)에서 같은 k가 만나는 이유", body: "A의 요청 시각은 k+r이고 bank 지연 1과 가로 이동 c를 더하면 도착 시각은 k+r+c+1입니다. B도 요청 k+c에 bank 지연 1과 세로 이동 r을 더해 같은 시각에 도착합니다. 이때만 두 valid가 함께 1이 되어 누산합니다."},
      {title: "6. 끝부분까지 관찰하기", body: "K개를 다 요청한 lane의 주소는 0으로 돌아가지만 이전 요청의 valid가 아직 1일 수 있습니다. active를 0으로 내려도 valid_out은 조합적으로 즉시 0이 되지 않고 다음 에지에서 0이 됩니다. 배열 안으로 들어간 데이터도 PE 사이를 이동하며 남은 MAC을 마칩니다."}
    ],
    signals: [
      {name:"active",meaning:"gemm_core가 COMPUTE 상태이면 1. 새 유효 읽기 요청을 허용합니다."},
      {name:"t",meaning:"COMPUTE 내부 카운터. 0부터 시작하며 bank 주소를 만드는 시간 기준입니다."},
      {name:"k_len",meaning:"각 lane에서 읽어야 하는 원소 수 K. 유효 k는 0…K−1입니다."},
      {name:"lanes_valid",meaning:"실제로 데이터가 있는 lane 수. A는 rows_valid, B는 cols_valid입니다."},
      {name:"rd_addr[i*AW +: AW]",meaning:"lane i의 bank 내부 칸 주소. 외부 메모리 바이트 주소가 아닙니다."},
      {name:"valid_out[i]",meaning:"직전 에지에서 등록된 in_range. bank rdata와 함께 현재 PE 입력의 유효성을 나타냅니다."}
    ],
    formulas: ["k_request(i,t) = t − i", "in_range = active ∧ (t ≥ i) ∧ (k < K) ∧ (i < lanes_valid)", "PE(r,c)의 k번째 MAC 시각: t = k + r + c + 1", "마지막 MAC t = K + ROWS + COLS − 2 → COMPUTE 길이 K + ROWS + COLS − 1"],
    pitfalls: ["RTL의 k는 16비트 unsigned입니다. t<i이면 뺄셈이 큰 값으로 감기므로 t≥i 검사가 필요합니다.", "현재 rd_addr가 0이라고 현재 valid_out도 0인 것은 아닙니다. 주소는 이번 요청, valid_out은 이전 요청의 결과입니다.", "README의 배열 단독 예제 t=0 MAC과 코어의 COMPUTE t=0은 기준이 다릅니다. 코어에는 bank 읽기 1사이클이 추가됩니다.", "유효 lane 밖에서는 0을 유효 데이터로 넣는 padding을 하지 않습니다. valid=0으로 MAC을 차단합니다.", "edge_feeder는 valid와 주소만 생성하며 ready로 멈추는 기능이 없습니다. COMPUTE에서는 모든 lane이 매 사이클 진행합니다."]
  },
  load: {
    title: "load_seq · 메모리 beat의 순서를 세는 카운터",
    summary: "A의 행들을 먼저, 이어서 B의 열들을 읽습니다. 현재 beat의 외부 주소와 목적지 bank·칸·유효 바이트 수를 알려 줍니다. 메모리를 직접 읽거나 데이터를 담는 모듈은 아닙니다.",
    steps: [
      {title:"1. beat와 bank 칸을 구분",body:"beat는 메모리에서 한 번에 받는 W바이트입니다. k는 그 beat가 bank에 들어갈 첫 칸이고 cnt는 실제 쓸 바이트 수입니다. 예를 들어 K=5, W=4이면 각 lane에서 (k=0,cnt=4), (k=4,cnt=1)의 두 beat를 처리합니다."},
      {title:"2. init이 첫 위치를 설정",body:"상승 에지에서 !rst_n이면 finished=1로 초기화합니다. 다음 우선순위인 init=1이면 phase_b=0, lane=0, k=0, addr=a_start, finished=0이 됩니다. init과 step이 동시에 1이어도 init이 우선합니다."},
      {title:"3. step이 성립해야 한 칸 전진",body:"현재 출력은 이번 beat를 가리킵니다. step=1이고 finished=0인 에지에서만 다음 beat로 이동합니다. 요청 쪽 step은 rd_req_valid && rd_req_ready, 응답 쪽 step은 LOAD && rd_rsp_valid입니다. ready가 0이면 요청 주소와 카운터를 그대로 유지합니다."},
      {title:"4. 행 안 → 다음 행 → B 단계",body:"k_left>W이면 k와 addr에 W를 더합니다. 현재 lane의 마지막 beat이고 다음 lane이 있으면 k=0, lane+1, addr+k_left입니다. 마지막 A lane까지 끝나면 phase_b=1, lane=k=0, addr=b_start로 바뀝니다. 마지막 B beat 뒤에는 finished=1이 되고 위치 값은 마지막 beat에 머뭅니다."},
      {title:"5. B는 열마다 연속 저장",body:"논리 행렬 B는 K×N이지만 메모리는 N×K의 전치 배치입니다. B[k][j]의 주소는 base_b+j×K+k입니다. 따라서 B의 열 j를 하나의 bank에 연속 저장할 수 있습니다. B를 일반 row-major로 넣으면 이 RTL의 주소 계산과 맞지 않습니다."},
      {title:"6. 같은 순서표를 요청·응답에 하나씩",body:"요청 순서표는 요청 수락 때, 응답 순서표는 응답 도착 때 움직입니다. 지연이 있어도 응답이 요청 순서를 지키면 n번째 응답의 목적지를 n번째 순서표 항목으로 알 수 있습니다. 요청·응답 카운터 값이 같을 필요는 없습니다. 이 방식은 순서가 뒤바뀌는 응답을 처리하지 못합니다."},
      {title:"7. 부분 beat는 mask로 보호",body:"W=4이고 cnt=1이면 wr_mask는 4'b0001입니다. rd_rsp_data의 최하위 바이트가 bank 칸 k에 들어갑니다. 메모리가 W바이트를 반환해도 cnt 밖 바이트는 쓰지 않습니다. 다음 lane 주소는 W가 아니라 남은 길이 k_left만 더해 K바이트 경계를 정확히 이어 갑니다."}
    ],
    signals: [
      {name:"init",meaning:"SETUP에서 1. 첫 A beat로 초기화하며 step보다 우선합니다."},
      {name:"step",meaning:"현재 beat를 처리했음을 알림. 1인 에지에 다음 항목으로 갑니다."},
      {name:"phase_b",meaning:"0이면 A 행, 1이면 B 열. 목적지 bank 종류를 결정합니다."},
      {name:"lane",meaning:"현재 타일 안의 A 행 번호 또는 B 열 번호. 전체 행렬 인덱스가 아닙니다."},
      {name:"k / cnt",meaning:"beat의 시작 bank 칸 / 이 beat에서 유효한 바이트 수."},
      {name:"addr",meaning:"이번 beat의 첫 바이트가 있는 외부 메모리 주소."},
      {name:"finished",meaning:"마지막 B beat를 처리한 뒤 1. 초기 reset에서도 1이며 init으로 0이 됩니다."}
    ],
    formulas: ["cnt = min(W, K − k)", "타일당 beat 수 = (rows_valid + cols_valid) × ceil(K / W)", "A 주소 = base_a + (i0 + lane) × K + k", "B 주소 = base_b + (j0 + lane) × K + k", "rsp_word = floor(rsp_k / W), wr_mask[j] = (j < rsp_cnt)"],
    pitfalls: ["finished가 1이어도 cnt·addr·lane은 마지막 항목 값을 유지합니다. finished 또는 valid를 확인해야 현재 전송이 있는지 알 수 있습니다.", "요청이 수락됐다고 bank에 데이터가 저장된 것은 아닙니다. bank 쓰기는 응답 도착 에지에서 일어납니다.", "마지막 응답 에지에서 rsp_finished가 1로 바뀌어도 FSM은 갱신 전 0을 봅니다. 다음 LOAD 사이클에서 finished를 보고 COMPUTE로 넘어갑니다.", "모듈 자체가 rows_valid=0, cols_valid=0, K=0 입력을 검증하지 않습니다. 학습용 사이트는 양수 범위를 사용합니다.", "W는 실제 bank word 구조와 맞아야 합니다. 현재 코어의 K_MAX=64에서는 2의 거듭제곱이고 K_MAX를 나누는 값을 사용합니다."]
  },
  core: {
    title: "gemm_core · 명령에서 결과 저장까지",
    summary: "INT8 A×B를 signed INT32로 누산합니다. 결과 C를 ROWS×COLS 타일로 나누고, 타일마다 SETUP → LOAD → COMPUTE → STORE를 순서대로 실행합니다. 두 타일의 로드·연산은 겹치지 않습니다.",
    steps: [
      {title:"1. IDLE: 명령을 한 번 저장",body:"IDLE에서 start=1인 상승 에지에 M,N,K와 A/B/C 기준 주소를 내부 레지스터에 저장합니다. 타일 원점 i0,j0을 0으로 만들고 SETUP으로 이동합니다. 다른 상태의 start는 새 명령으로 받지 않습니다."},
      {title:"2. SETUP: 새 타일 준비",body:"현재 타일의 rows_valid=min(ROWS,M−i0), cols_valid=min(COLS,N−j0)를 정합니다. 두 load_seq를 같은 시작점으로 초기화하고 모든 PE의 누산값·전달 데이터·valid를 0으로 지웁니다. 이 상태는 1사이클입니다."},
      {title:"3. LOAD: 메모리 → A/B bank",body:"요청 load_seq가 주소를 내고 valid&&ready인 요청만 전진합니다. 응답 load_seq는 순서대로 돌아온 beat의 bank와 칸을 지정합니다. 유효 응답만 bank에 씁니다. 마지막 응답을 저장한 다음 LOAD 사이클에서 rsp_finished를 확인한 뒤 COMPUTE로 넘어갑니다."},
      {title:"4. COMPUTE: bank → PE → 누산",body:"t=0부터 A/B edge_feeder가 lane별 k=t−lane 주소를 만듭니다. bank 읽기와 valid 등록에 1사이클이 걸리므로 첫 MAC은 t=1입니다. A는 오른쪽, B는 아래로 이동합니다. 각 PE는 두 valid가 모두 1일 때만 acc += signed(A)×signed(B)를 수행합니다."},
      {title:"5. 끝까지 기다린 후 STORE",body:"t_last=K+ROWS+COLS−2인 에지까지 COMPUTE를 유지합니다. 이 마지막 에지에서 마지막 MAC도 반영되고 STORE로 바뀝니다. STORE에서는 유효 PE의 acc를 행 우선으로 하나씩 골라 INT32 4바이트로 씁니다. wr_ready=0이면 주소·데이터·카운터를 유지합니다."},
      {title:"6. 다음 타일은 오른쪽부터",body:"타일 저장을 마치면 먼저 j0에 COLS를 더해 오른쪽 타일로 갑니다. 오른쪽 끝이면 j0=0, i0+=ROWS로 아래 타일 행을 시작합니다. 새 타일에서는 SETUP부터 반복하며 필요한 A와 B를 모두 다시 읽습니다. K 전체는 한 번에 bank에 담으며 K 방향 타일 분할은 없습니다."},
      {title:"7. DONE: 전체 명령 완료",body:"마지막 타일의 마지막 쓰기가 수락되면 DONE으로 바뀝니다. DONE 동안 done=1, busy=1이며 1사이클 뒤 IDLE로 돌아가 busy=0이 됩니다. done은 STORE 시작이나 COMPUTE 종료를 뜻하는 신호가 아닙니다."}
    ],
    signals: [
      {name:"M,N,K / ROWS,COLS",meaning:"M,N,K는 명령의 행렬 크기. ROWS,COLS는 하드웨어 PE 배열 크기이며 서로 다릅니다."},
      {name:"i0,j0",meaning:"현재 결과 타일의 전체 C 행·열 원점."},
      {name:"rows_valid,cols_valid",meaning:"타일에 실제 데이터가 존재하는 행·열 수. LOAD·STORE 크기와 lane valid를 정합니다."},
      {name:"req_fire / rsp_fire",meaning:"읽기 요청 수락 / LOAD 중 응답 도착. 서로 다른 load_seq를 전진시킵니다."},
      {name:"t / t_last",meaning:"COMPUTE 카운터 / 종료 비교 값. 마지막 t를 포함해 총 K+ROWS+COLS−1사이클입니다."},
      {name:"st_r,st_c / st_addr",meaning:"STORE할 PE의 타일 내부 좌표 / C 외부 메모리 바이트 주소."},
      {name:"busy / done",meaning:"busy는 IDLE 이외 모든 상태에서 1. done은 DONE 상태의 한 사이클만 1입니다."}
    ],
    formulas: ["C[i,j] = Σ(k=0…K−1) A[i,k] × B[k,j]", "C 주소 = base_c + (i × N + j) × 4", "SETUP=1, LOAD=(rv+cv)×ceil(K/W)+L+1, COMPUTE=K+ROWS+COLS−1, STORE=rv×cv", "T_busy = Σ타일(SETUP+LOAD+COMPUTE+STORE) + DONE(1), ready 정지 없음 기준", "타일 수 = ceil(M/ROWS) × ceil(N/COLS)"],
    pitfalls: ["경계 타일에서 유효 PE가 적어도 COMPUTE는 전체 ROWS,COLS 기준의 고정 길이입니다. LOAD와 STORE만 실제 rv,cv에 따라 줄어듭니다.", "입력은 signed INT8, 곱은 signed 16비트, 누산·출력은 signed INT32입니다. 버스의 0xFF는 입력 값으로 −1이며 255가 아닙니다.", "A/B의 원소 간격은 1바이트지만 C는 4바이트입니다. C의 다음 행 주소는 N×4바이트를 더합니다.", "LOAD 응답은 요청 순서를 지켜야 합니다. 응답 ready는 없으며 코어는 LOAD 중 도착한 응답을 즉시 받습니다.", "사이트는 RTL 동작을 설명하는 소프트웨어 재현입니다. 브라우저에서 Verilog를 직접 실행하는 것은 아니며, RTL 대조 검증과 구분해 읽어야 합니다."]
  }
};
