`timescale 1ns/1ps

// tb_gemm_core : GEMM 코어 시스템 검증 (S2)
//
// 입력 파일 (scripts/run_core_tests.py가 만든다)
//   build/mem_init.hex   : 시작 메모리. 모든 명령의 A, B가 들어 있다.
//   build/mem_expect.hex : 모든 명령이 끝난 뒤 기대하는 메모리. C 영역이 정답으로 채워져 있다.
//   build/cmds.hex       : 첫 줄은 명령 수, 이후 명령마다 M, N, K, base_a, base_b, base_c, int8_en, mult, shift
//   build/acc_expect.hex : INT8 명령이 있을 때만 읽는다. requant 전 INT32 정답 (칸 번호 = C 원소의 메모리 주소)
//
// 확인하는 것
//   - 명령을 연속으로 실행한 뒤 메모리 전체가 기대값과 같다 (C 밖에는 쓰지 않았다)
//   - C의 모든 바이트가 정확히 한 번씩 쓰였다
//   - STORE 동안 유효한 PE의 acc는 이미 최종 정답이다 (COMPUTE가 끝난 뒤에 STORE를 시작했다)
//   - start 다음 사이클에 mult, shift, int8_en을 바꿔도 결과가 같다 (코어가 복사본을 쓴다)
//   - STORE 동안 유효 범위 밖 PE의 acc는 0이다 (padding을 배열에 넣지 않았다)
//   - valid/ready 규칙: ready = 0이라 전송이 성립하지 않은 다음 사이클에도 valid와 주소(쓰기는 데이터까지)가 그대로다
//
// 메모리 모델: 읽기 응답은 요청이 성립하고 RD_LAT사이클 뒤에 돌아온다 (기본 1).
//   요청 하나에 요청 주소부터 연속 RD_BYTES바이트를 돌려준다 (기본 1). 주소 정렬 제약은 두지 않는다.
//   읽기 요청과 쓰기의 ready는 사이클마다 STALL_PCT% 확률로 0이 된다 (기본 0: 항상 ready).
//   난수 seed는 +stall_seed=N으로 정하므로 같은 seed면 같은 stall 패턴이 나온다.
//   명령마다 ready = 0 때문에 전송이 미뤄진 사이클 수(rd_stall, wr_stall)를 출력한다.
module tb_gemm_core;

    parameter     ROWS = 4;
    parameter     COLS = 4;
    parameter     RD_LAT = 1;   // 메모리 읽기 지연 L (사이클, 1 이상)
    parameter     RD_BYTES = 1; // 메모리 읽기 beat 하나의 바이트 수 W
    parameter     STALL_PCT = 0; // 사이클마다 ready를 0으로 내릴 확률 (%, 0 .. 100)

    localparam    K_MAX     = 64;
    localparam    AW        = 16;
    localparam    MEM_BYTES = 1 << AW;
    localparam    ACC_W     = 16 + $clog2(K_MAX);   // PE 누산기 폭 (gemm_core와 같은 식)
    localparam    MAX_CMDS  = 8;
    localparam    CW        = 9;            // 명령 하나의 값 개수

    reg           clk;
    reg           rst_n;

    reg           start;
    reg  [15:0]   cmd_m, cmd_n, cmd_k;
    reg  [AW-1:0] cmd_base_a, cmd_base_b, cmd_base_c;
    reg           cmd_int8;
    reg signed [15:0] cmd_mult;
    reg  [4:0]    cmd_shift;
    wire          busy;
    wire          done;

    wire          rd_req_valid;
    wire [AW-1:0] rd_req_addr;
    wire          rd_rsp_valid;
    wire [RD_BYTES*8-1:0] rd_rsp_data;

    wire          wr_valid;
    wire [AW-1:0] wr_addr;
    wire [3:0]    wr_strb;
    wire [31:0]   wr_data;

    reg [7:0]  mem        [0:MEM_BYTES-1];
    reg [7:0]  mem_expect [0:MEM_BYTES-1];
    reg        written    [0:MEM_BYTES-1];   // C 바이트가 이미 쓰였는지
    reg [31:0] acc_expect [0:MEM_BYTES-1];   // INT8 명령의 requant 전 정답
    reg [15:0] cmds       [0:CW*MAX_CMDS];

    integer num_cmds;
    reg     any_int8 = 1'b0;
    integer ci, i;          // 메인 시나리오용
    integer wi;             // 쓰기 모델용
    integer pr, pc;         // STORE 중 PE 확인용
    integer exp_addr;
    reg [31:0] exp_word;
    integer cycles;
    integer rd_stall_total, wr_stall_total;   // ready = 0 때문에 전송이 미뤄진 사이클 수 (누적)
    integer rd_stall0, wr_stall0;             // 명령 시작 때의 누적값

    // 메모리 ready: 정해진 seed의 난수로 사이클마다 정한다
    reg     rd_req_ready;
    reg     wr_ready;
    integer rnd_rd, rnd_wr;

    gemm_core #(
        .ROWS(ROWS), .COLS(COLS), .K_MAX(K_MAX), .AW(AW), .RD_BYTES(RD_BYTES)
    ) dut (
        .clk(clk), .rst_n(rst_n),
        .start(start),
        .m_len(cmd_m), .n_len(cmd_n), .k_len(cmd_k),
        .base_a(cmd_base_a), .base_b(cmd_base_b), .base_c(cmd_base_c),
        .int8_en(cmd_int8), .mult(cmd_mult), .shift(cmd_shift),
        .busy(busy), .done(done),
        .rd_req_valid(rd_req_valid), .rd_req_ready(rd_req_ready), .rd_req_addr(rd_req_addr),
        .rd_rsp_valid(rd_rsp_valid), .rd_rsp_data(rd_rsp_data),
        .wr_valid(wr_valid), .wr_ready(wr_ready), .wr_addr(wr_addr),
        .wr_strb(wr_strb), .wr_data(wr_data)
    );

    // 100MHz 클럭
    initial clk = 1'b0;
    always #5 clk = ~clk;

    initial begin
        if (!$value$plusargs("stall_seed=%d", rnd_rd))
            rnd_rd = 1;
        rnd_wr = rnd_rd + 7919;                         // 읽기와 쓰기는 서로 다른 난수열
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            rd_req_ready <= 1'b1;
            wr_ready     <= 1'b1;
        end else begin
            rd_req_ready <= ({$random(rnd_rd)} % 100) >= STALL_PCT;
            wr_ready     <= ({$random(rnd_wr)} % 100) >= STALL_PCT;
        end
    end

    // valid/ready 규칙 확인: 전송이 성립하지 않은 사이클 다음에도 valid, 주소, 데이터가 그대로여야 한다
    reg           rd_hold, wr_hold;
    reg [AW-1:0]  rd_addr_q, wr_addr_q;
    reg [31:0]    wr_data_q;
    reg [3:0]     wr_strb_q;

    always @(posedge clk) begin
        if (!rst_n) begin
            rd_hold        <= 1'b0;
            wr_hold        <= 1'b0;
            rd_stall_total <= 0;
            wr_stall_total <= 0;
        end else begin
            if (rd_hold && (!rd_req_valid || rd_req_addr !== rd_addr_q))
                $fatal(1, "FAIL protocol: read request changed while stalled (valid=%b addr=%0d, was %0d)",
                       rd_req_valid, rd_req_addr, rd_addr_q);
            if (wr_hold && (!wr_valid || wr_addr !== wr_addr_q || wr_data !== wr_data_q || wr_strb !== wr_strb_q))
                $fatal(1, "FAIL protocol: write changed while stalled (valid=%b addr=%0d, was %0d)",
                       wr_valid, wr_addr, wr_addr_q);
            rd_hold   <= rd_req_valid && !rd_req_ready;
            wr_hold   <= wr_valid && !wr_ready;
            rd_addr_q <= rd_req_addr;
            wr_addr_q <= wr_addr;
            wr_data_q <= wr_data;
            wr_strb_q <= wr_strb;
            if (rd_req_valid && !rd_req_ready) rd_stall_total <= rd_stall_total + 1;
            if (wr_valid && !wr_ready)         wr_stall_total <= wr_stall_total + 1;
        end
    end

    // 메모리 읽기: valid && ready인 사이클에 요청이 성립하고, RD_LAT사이클 뒤에 응답한다.
    // valid와 data를 RD_LAT칸짜리 shift register로 나란히 민다 (칸 하나 = FF 하나 = 1사이클).
    // RD_LAT = 1이면 요청 다음 사이클에 응답한다 (S2 기본값).
    reg        rsp_v_pipe [0:RD_LAT-1];
    reg [RD_BYTES*8-1:0] rsp_d_pipe [0:RD_LAT-1];
    integer    li, bj;

    always @(posedge clk) begin
        if (!rst_n) begin
            for (li = 0; li < RD_LAT; li = li + 1)
                rsp_v_pipe[li] <= 1'b0;
        end else begin
            rsp_v_pipe[0] <= rd_req_valid && rd_req_ready; // 1칸째: 요청이 성립한 사이클의 값을 담는다
            for (bj = 0; bj < RD_BYTES; bj = bj + 1)     // 요청 주소부터 연속 RD_BYTES바이트
                rsp_d_pipe[0][bj*8 +: 8] <= mem[rd_req_addr + bj];
            for (li = 1; li < RD_LAT; li = li + 1) begin
                rsp_v_pipe[li] <= rsp_v_pipe[li-1];     // 한 사이클에 한 칸씩 이동
                rsp_d_pipe[li] <= rsp_d_pipe[li-1];
            end
        end
    end

    assign rd_rsp_valid = rsp_v_pipe[RD_LAT-1];         // 마지막 칸이 코어로 나간다
    assign rd_rsp_data  = rsp_d_pipe[RD_LAT-1];

    // 메모리 쓰기: valid && ready인 사이클에 C 원소 하나를 little-endian으로 저장한다.
    //   wr_strb[i] = 1인 바이트만 wr_addr + i에 쓴다. INT32는 4바이트, INT8은 1바이트다.
    always @(posedge clk) begin
        if (rst_n && wr_valid && wr_ready) begin
            if (wr_strb !== (dut.int8_en_r ? 4'b0001 : 4'b1111))
                $fatal(1, "FAIL write: strobe %b in int8_en=%b", wr_strb, dut.int8_en_r);
            if (!dut.int8_en_r && wr_addr[1:0] != 2'b00)
                $fatal(1, "FAIL write: unaligned address %0d", wr_addr);
            for (wi = 0; wi < 4; wi = wi + 1) if (wr_strb[wi]) begin
                if (written[wr_addr + wi])
                    $fatal(1, "FAIL write: address %0d written twice", wr_addr + wi);
                mem[wr_addr + wi]     <= wr_data[wi*8 +: 8];
                written[wr_addr + wi] <= 1'b1;
            end
        end
    end

    // STORE 동안 PE 상태 확인 (코어 내부 신호를 직접 본다)
    //   유효한 PE        : acc가 이미 최종 정답 C[i0+r][j0+c]와 같아야 한다
    //   유효 범위 밖 PE  : MAC을 하지 않았으므로 acc가 0이어야 한다
    always @(posedge clk) begin
        if (rst_n && dut.state == dut.ST_STORE) begin
            for (pr = 0; pr < ROWS; pr = pr + 1) begin
                for (pc = 0; pc < COLS; pc = pc + 1) begin
                    if (pr < dut.rows_valid && pc < dut.cols_valid) begin
                        exp_addr = dut.base_c_r + ((dut.i0 + pr) * dut.n_r + dut.j0 + pc) * (dut.int8_en_r ? 1 : 4);
                        if (dut.int8_en_r)
                            exp_word = acc_expect[exp_addr];
                        else
                            exp_word = {mem_expect[exp_addr + 3], mem_expect[exp_addr + 2],
                                        mem_expect[exp_addr + 1], mem_expect[exp_addr]};
                        if ($signed(dut.acc_out[(pr*COLS + pc)*ACC_W +: ACC_W]) !== $signed(exp_word))
                            $fatal(1, "FAIL store before compute finished: PE(%0d,%0d) acc=%0d expected=%0d in tile i0=%0d j0=%0d",
                                   pr, pc, $signed(dut.acc_out[(pr*COLS + pc)*ACC_W +: ACC_W]),
                                   $signed(exp_word), dut.i0, dut.j0);
                    end else if (dut.acc_out[(pr*COLS + pc)*ACC_W +: ACC_W] !== {ACC_W{1'b0}}) begin
                        $fatal(1, "FAIL padding PE(%0d,%0d) acc=%0d in tile i0=%0d j0=%0d",
                               pr, pc, $signed(dut.acc_out[(pr*COLS + pc)*ACC_W +: ACC_W]),
                               dut.i0, dut.j0);
                    end
                end
            end
        end
    end

    initial begin
        $readmemh("build/mem_init.hex", mem);
        $readmemh("build/mem_expect.hex", mem_expect);
        $readmemh("build/cmds.hex", cmds);
        for (i = 0; i < MEM_BYTES; i = i + 1)
            written[i] = 1'b0;

        rst_n      = 1'b0;
        start      = 1'b0;
        cmd_m      = 0;
        cmd_n      = 0;
        cmd_k      = 0;
        cmd_base_a = 0;
        cmd_base_b = 0;
        cmd_base_c = 0;
        cmd_int8   = 0;
        cmd_mult   = 0;
        cmd_shift  = 0;

        @(negedge clk);
        @(negedge clk);
        rst_n = 1'b1;

        num_cmds = cmds[0];
        for (ci = 0; ci < num_cmds; ci = ci + 1)
            if (cmds[7 + CW*ci] != 0)
                any_int8 = 1'b1;
        if (any_int8)
            $readmemh("build/acc_expect.hex", acc_expect);

        for (ci = 0; ci < num_cmds; ci = ci + 1) begin
            // IDLE에서 명령을 넣고 start를 1사이클 올린다
            @(negedge clk);
            cmd_m      = cmds[1 + CW*ci];
            cmd_n      = cmds[2 + CW*ci];
            cmd_k      = cmds[3 + CW*ci];
            cmd_base_a = cmds[4 + CW*ci];
            cmd_base_b = cmds[5 + CW*ci];
            cmd_base_c = cmds[6 + CW*ci];
            cmd_int8   = cmds[7 + CW*ci];
            cmd_mult   = cmds[8 + CW*ci];
            cmd_shift  = cmds[9 + CW*ci];
            if (cmd_k < 1 || cmd_k > K_MAX)
                $fatal(1, "FAIL cmd %0d: K=%0d is outside 1..%0d", ci, cmd_k, K_MAX);
            rd_stall0 = rd_stall_total;
            wr_stall0 = wr_stall_total;
            start = 1'b1;
            @(negedge clk);
            start = 1'b0;
            // 실행 중에 바깥 값이 바뀌는 상황을 만든다
            cmd_int8  = ~cmd_int8;
            cmd_mult  = ~cmd_mult;
            cmd_shift = ~cmd_shift;

            // busy인 사이클 수 = SETUP부터 DONE까지
            cycles = 0;
            while (busy) begin
                @(negedge clk);
                cycles = cycles + 1;
            end
            $display("CMD %0d: M=%0d N=%0d K=%0d cycles=%0d rd_stall=%0d wr_stall=%0d", ci, cmd_m, cmd_n, cmd_k,
                     cycles, rd_stall_total - rd_stall0, wr_stall_total - wr_stall0);
        end

        // 모든 C 바이트가 쓰였는지
        for (ci = 0; ci < num_cmds; ci = ci + 1)
            for (i = 0; i < cmds[1 + CW*ci] * cmds[2 + CW*ci] * (cmds[7 + CW*ci] ? 1 : 4); i = i + 1)
                if (!written[cmds[6 + CW*ci] + i])
                    $fatal(1, "FAIL cmd %0d: C byte at address %0d was not written",
                           ci, cmds[6 + CW*ci] + i);

        // 메모리 전체 비교
        for (i = 0; i < MEM_BYTES; i = i + 1)
            if (mem[i] !== mem_expect[i])
                $fatal(1, "FAIL memory[%0d] = %h, expected %h", i, mem[i], mem_expect[i]);

        $display("PASS: ROWS=%0d COLS=%0d, %0d commands", ROWS, COLS, num_cmds);
        $finish;
    end

`ifdef DUMP
    initial begin
        $dumpfile("build/core.vcd");
        $dumpvars(0, tb_gemm_core);
    end
`endif

    // 무한 대기 방지 (100ms = 1000만 사이클)
    initial begin
        #100000000;
        $fatal(1, "FAIL: simulation timeout");
    end

endmodule
