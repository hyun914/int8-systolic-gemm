`timescale 1ns/1ps

module gemm_core #(
    parameter ROWS     = 4,
    parameter COLS     = 4,
    parameter K_MAX    = 64,             // 버퍼에 담을 수 있는 최대 K
    parameter AW       = 16,             // 메모리 바이트 주소 폭
    parameter MULT_W   = 16,             // requant mult 폭
    parameter RD_BYTES = 1               // 메모리 읽기 beat 하나의 바이트 수 W
)(
    input  wire          clk,
    input  wire          rst_n,

    // 명령
    input  wire          start,          // IDLE에서 1사이클 펄스
    input  wire [15:0]   m_len,
    input  wire [15:0]   n_len,
    input  wire [15:0]   k_len,          // 1 <= K <= K_MAX
    input  wire [AW-1:0] base_a,
    input  wire [AW-1:0] base_b,
    input  wire [AW-1:0] base_c,
    input  wire          int8_en,        // C 저장 형식. 1: INT8 (requant), 0: INT32
    input  wire signed [MULT_W-1:0] mult, // requant scale = mult / 2^shift
    input  wire [4:0]    shift,
    output wire          busy,
    output wire          done,           // 마지막 결과를 쓴 다음 사이클에 1사이클 펄스

    // 메모리 읽기
    input  wire          rd_req_ready,
    output wire          rd_req_valid,
    output wire [AW-1:0] rd_req_addr,
    input  wire          rd_rsp_valid,
    input  wire [RD_BYTES*8-1:0] rd_rsp_data,

    // 메모리 쓰기
    input  wire          wr_ready,
    output wire          wr_valid,
    output wire [AW-1:0] wr_addr,
    output wire [31:0]   wr_data,
    output wire [3:0]    wr_strb         // 유효한 바이트. INT32: 1111, INT8: 0001
);

    localparam BAW = $clog2(K_MAX);      // bank 칸 주소 폭
    localparam LW  = $clog2(RD_BYTES);   // bank word 안 바이트 번호 폭 (RD_BYTES는 2의 거듭제곱)

    // 누산기 폭: INT8 곱 16비트를 최대 K_MAX번 더해도 overflow가 없는 폭 (K_MAX = 64이면 22)
    localparam ACC_W = 16 + $clog2(K_MAX);

    // 상태 흐름: IDLE -> SETUP -> LOAD -> COMPUTE -> STORE -> (다음 타일이면 SETUP, 마지막 타일이면 DONE) -> IDLE
    localparam [2:0] ST_IDLE    = 3'd0,  // 명령을 기다린다
                     ST_SETUP   = 3'd1,  // 타일 시작: 누산기 clear, load_seq 초기화 (1사이클)
                     ST_LOAD    = 3'd2,  // A, B 타일을 bank로 읽어 온다
                     ST_COMPUTE = 3'd3,  // bank에서 skew를 걸어 systolic array에 공급한다
                     ST_STORE   = 3'd4,  // 유효한 결과만 메모리에 쓴다
                     ST_DONE    = 3'd5;  // done 펄스 (1사이클)
    reg [2:0]    state;

    // 명령 레지스터 (start에서 받아 둔다. 이후 명령 입력이 바뀌어도 영향 없음)
    reg [15:0]   m_r, n_r, k_r;
    reg [AW-1:0] base_a_r, base_b_r, base_c_r;
    reg          int8_en_r;
    reg signed [MULT_W-1:0] mult_r;
    reg [4:0]    shift_r;

    // 현재 타일의 시작 위치: C[i0 .. i0+ROWS-1][j0 .. j0+COLS-1]
    reg [15:0] i0, j0;

    // 경계 타일이면 유효 행/열 수가 ROWS, COLS보다 작다
    wire [15:0] rows_left  = m_r - i0;
    wire [15:0] cols_left  = n_r - j0;
    wire [15:0] rows_valid = (rows_left < ROWS) ? rows_left : ROWS;
    wire [15:0] cols_valid = (cols_left < COLS) ? cols_left : COLS;
    wire        last_tile  = (i0 + ROWS >= m_r) && (j0 + COLS >= n_r);

    // 타일 시작 주소: A[i0][0], B[0][j0], C[i0][j0]
    wire [AW-1:0] a_start = base_a_r + i0 * k_r;
    wire [AW-1:0] b_start = base_b_r + j0 * k_r;
    wire [1:0]    c_shift = int8_en_r ? 2'd0 : 2'd2;   // C 원소 크기 = 2^c_shift바이트 (INT8 1, INT32 4)
    wire [AW-1:0] c_start = base_c_r + ((i0 * n_r + j0) << c_shift);

    // LOAD: 요청 순서와 응답 순서
    wire seq_init = (state == ST_SETUP);

    wire          req_fire = rd_req_valid && rd_req_ready;
    wire [AW-1:0] req_addr;
    wire          req_finished;

    load_seq #(.AW(AW), .W(RD_BYTES))
    u_req_seq (
        .clk(clk),
        .rst_n(rst_n),
        .init(seq_init),
        .step(req_fire),
        .rows_valid(rows_valid),
        .cols_valid(cols_valid),
        .k_len(k_r),
        .a_start(a_start),
        .b_start(b_start),
        .phase_b(),
        .lane(),
        .k(),
        .cnt(),
        .addr(req_addr),
        .finished(req_finished)
    );

    assign rd_req_valid = (state == ST_LOAD) && !req_finished;
    assign rd_req_addr  = req_addr;

    wire        rsp_fire = (state == ST_LOAD) && rd_rsp_valid;
    wire        rsp_phase_b;
    wire [15:0] rsp_lane;
    wire [15:0] rsp_k;
    wire [15:0] rsp_cnt;                 // 이번 응답 beat에서 쓸모 있는 바이트 수
    wire        rsp_finished;

    load_seq #(.AW(AW), .W(RD_BYTES))
    u_rsp_seq (
        .clk(clk),
        .rst_n(rst_n),
        .init(seq_init),
        .step(rsp_fire),
        .rows_valid(rows_valid),
        .cols_valid(cols_valid),
        .k_len(k_r),
        .a_start(a_start),
        .b_start(b_start),
        .phase_b(rsp_phase_b),
        .lane(rsp_lane),
        .k(rsp_k),
        .cnt(rsp_cnt),
        .addr(),
        .finished(rsp_finished)
    );

    // 입력 버퍼: A는 행마다 bank 하나, B는 열마다 bank 하나
    // bank 안 주소는 k이다: A bank r의 k번 칸 = A[i0+r][k], B bank c의 k번 칸 = B[k][j0+c]
    // 응답 beat 하나는 bank 하나의 word rsp_k / RD_BYTES에 한 번에 쓴다 (rsp_k는 항상 RD_BYTES의 배수)
    localparam [ROWS-1:0] ONE_A = 1;
    localparam [COLS-1:0] ONE_B = 1;

    wire [ROWS-1:0] a_wr_en = (rsp_fire && !rsp_phase_b) ? (ONE_A << rsp_lane) : {ROWS{1'b0}};
    wire [COLS-1:0] b_wr_en = (rsp_fire &&  rsp_phase_b) ? (ONE_B << rsp_lane) : {COLS{1'b0}};

    // beat의 앞쪽 rsp_cnt바이트만 쓴다 (행(열)의 마지막 beat는 K의 나머지만큼)
    wire [BAW-LW-1:0]   rsp_word = rsp_k[BAW-1:LW];
    wire [RD_BYTES-1:0] rsp_mask;
    genvar mj;
    generate
        for (mj = 0; mj < RD_BYTES; mj = mj + 1) begin : g_mask
            assign rsp_mask[mj] = (mj < rsp_cnt);
        end
    endgenerate

    wire [ROWS*BAW-1:0] a_rd_addr;
    wire [ROWS*8-1:0]   a_rd_data;
    wire [COLS*BAW-1:0] b_rd_addr;
    wire [COLS*8-1:0]   b_rd_data;

    bank_buffer #(.NBANK(ROWS), .DEPTH(K_MAX), .AW(BAW), .WB(RD_BYTES))
    u_abuf (
        .clk(clk),
        .wr_en(a_wr_en),
        .wr_word(rsp_word),
        .wr_mask(rsp_mask),
        .wr_data(rd_rsp_data),
        .rd_addr(a_rd_addr),
        .rd_data(a_rd_data)
    );

    bank_buffer #(.NBANK(COLS), .DEPTH(K_MAX), .AW(BAW), .WB(RD_BYTES))
    u_bbuf (
        .clk(clk),
        .wr_en(b_wr_en),
        .wr_word(rsp_word),
        .wr_mask(rsp_mask),
        .wr_data(rd_rsp_data),
        .rd_addr(b_rd_addr),
        .rd_data(b_rd_data)
    );

    // COMPUTE: bank 읽기 주소와 valid를 skew 규칙대로 만들어 배열에 공급한다
    reg  [15:0] t;                       // COMPUTE 사이클 번호
    wire computing = (state == ST_COMPUTE);

    // bank 읽기 1사이클 때문에 배열이 보는 skew 시간은 t-1이다.
    // 마지막 MAC은 배열 시간 K+ROWS+COLS-3, 즉 t = K+ROWS+COLS-2에서 일어난다.
    wire [15:0] t_last = k_r + ROWS + COLS - 2;

    wire [ROWS-1:0] a_valid;
    wire [COLS-1:0] b_valid;

    edge_feeder #(.NLANE(ROWS), .AW(BAW))
    u_afeed (
        .clk(clk),
        .rst_n(rst_n),
        .active(computing),
        .t(t),
        .k_len(k_r),
        .lanes_valid(rows_valid),
        .rd_addr(a_rd_addr),
        .valid_out(a_valid)
    );

    edge_feeder #(.NLANE(COLS), .AW(BAW))
    u_bfeed (
        .clk(clk),
        .rst_n(rst_n),
        .active(computing),
        .t(t),
        .k_len(k_r),
        .lanes_valid(cols_valid),
        .rd_addr(b_rd_addr),
        .valid_out(b_valid)
    );

    wire [ROWS*COLS*ACC_W-1:0] acc_out;

    systolic_array #(.ROWS(ROWS), .COLS(COLS), .ACC_W(ACC_W))
    u_array (
        .clk(clk),
        .rst_n(rst_n),
        .clear(state == ST_SETUP),
        .a_in(a_rd_data),
        .a_valid_in(a_valid),
        .b_in(b_rd_data),
        .b_valid_in(b_valid),
        .acc_out(acc_out)
    );

    // STORE: PE(r,c)의 acc를 C[i0+r][j0+c]에 쓴다 (r < rows_valid, c < cols_valid만)
    reg  [15:0]   st_r, st_c;
    reg  [AW-1:0] st_addr;               // 지금 쓸 원소의 주소
    reg  [AW-1:0] st_row;                // 지금 행의 첫 원소 주소

    // STORE pipeline: PE 결과 선택 -> [sel] -> 곱셈 -> [out] -> 반올림, shift, clamp -> 메모리
    //   각 단은 비어 있거나 이번 클럭에 비워질 때만 새 값을 받는다 (메모리가 멈추면 값을 유지한다)
    //   register가 두 단이라 STORE는 타일마다 rows_valid*cols_valid + 2 사이클이다
    reg               st_sent;           // 타일의 모든 결과를 sel로 넘겼다
    reg               sel_valid;
    reg               sel_last;
    reg  [AW-1:0]     sel_addr;
    reg signed [ACC_W-1:0] sel_acc;
    reg               out_valid;
    reg               out_last;
    reg  [AW-1:0]     out_addr;
    reg signed [ACC_W-1:0] out_acc;      // INT32 출력용. INT8은 requant 안의 product를 쓴다

    wire st_pending = (state == ST_STORE) && !st_sent;
    wire out_en     = !out_valid || wr_ready;
    wire sel_fire   = sel_valid && out_en;                 // sel -> out
    wire st_en      = !sel_valid || out_en;
    wire st_fire    = st_pending && st_en;                 // PE -> sel
    wire st_last    = (st_r == rows_valid - 1) && (st_c == cols_valid - 1);
    wire out_done   = out_valid && wr_ready && out_last;   // 타일의 마지막 결과를 메모리가 받았다

    assign wr_valid = out_valid;
    assign wr_addr  = out_addr;

    // PE별로 나눈 뒤 번호로 고른다. acc_out을 변하는 위치에서 바로 자르면 mux 대신 큰 shifter로 합성된다
    wire signed [ACC_W-1:0] acc_pe [0:ROWS*COLS-1];
    genvar p;
    generate
        for (p = 0; p < ROWS*COLS; p = p + 1) begin : g_acc
            assign acc_pe[p] = acc_out[p*ACC_W +: ACC_W];
        end
    endgenerate
    wire signed [ACC_W-1:0] st_acc = acc_pe[st_r*COLS + st_c];
    wire signed [7:0]  st_q;

    requant #(.MULT_W(MULT_W), .IN_W(ACC_W))
    u_requant (
        .clk(clk),
        .en(sel_fire),
        .acc_in(sel_acc),
        .mult(mult_r),
        .shift(shift_r),
        .q_out(st_q)
    );

    assign wr_strb = int8_en_r ? 4'b0001 : 4'b1111;
    assign wr_data = int8_en_r ? {24'd0, st_q} : {{(32-ACC_W){out_acc[ACC_W-1]}}, out_acc};

    always @(posedge clk) begin
        if (!rst_n) begin
            sel_valid <= 1'b0;
            out_valid <= 1'b0;
        end else begin
            if (st_en)  sel_valid <= st_pending;
            if (out_en) out_valid <= sel_valid;
        end

        if (st_fire) begin
            sel_addr <= st_addr;
            sel_last <= st_last;
            sel_acc  <= st_acc;
        end

        if (sel_fire) begin
            out_addr <= sel_addr;
            out_last <= sel_last;
            out_acc  <= sel_acc;
        end
    end

    // 상태 전이
    always @(posedge clk) begin
        if (!rst_n) begin
            state    <= ST_IDLE;
            m_r      <= 16'd0;
            n_r      <= 16'd0;
            k_r      <= 16'd0;
            base_a_r <= {AW{1'b0}};
            base_b_r <= {AW{1'b0}};
            base_c_r <= {AW{1'b0}};
            int8_en_r<= 1'b0;
            mult_r   <= {MULT_W{1'b0}};
            shift_r  <= 5'd0;
            i0       <= 16'd0;
            j0       <= 16'd0;
            t        <= 16'd0;
            st_r     <= 16'd0;
            st_c     <= 16'd0;
            st_addr  <= {AW{1'b0}};
            st_row   <= {AW{1'b0}};
        end else begin
            case (state)
                ST_IDLE: begin
                    if (start) begin
                        m_r      <= m_len;
                        n_r      <= n_len;
                        k_r      <= k_len;
                        base_a_r <= base_a;
                        base_b_r <= base_b;
                        base_c_r <= base_c;
                        int8_en_r<= int8_en;
                        mult_r   <= mult;
                        shift_r  <= shift;
                        i0       <= 16'd0;
                        j0       <= 16'd0;
                        state    <= ST_SETUP;
                    end
                end

                ST_SETUP: begin
                    state <= ST_LOAD;
                end

                ST_LOAD: begin
                    // 마지막 응답까지 bank에 쓰고 나면 COMPUTE로
                    if (rsp_finished) begin
                        t     <= 16'd0;
                        state <= ST_COMPUTE;
                    end
                end

                ST_COMPUTE: begin
                    t <= t + 1'b1;
                    if (t == t_last) begin
                        st_sent <= 1'b0;
                        st_r    <= 16'd0;
                        st_c    <= 16'd0;
                        st_addr <= c_start;
                        st_row  <= c_start;
                        state   <= ST_STORE;
                    end
                end

                ST_STORE: begin
                    if (st_fire) begin
                        if (st_last) begin
                            st_sent <= 1'b1;
                        end else if (st_c == cols_valid - 1) begin
                            // 다음 행: C의 한 행은 N개 원소
                            st_c    <= 16'd0;
                            st_r    <= st_r + 1'b1;
                            st_row  <= st_row + (n_r << c_shift);
                            st_addr <= st_row + (n_r << c_shift);
                        end else begin
                            st_c    <= st_c + 1'b1;
                            st_addr <= st_addr + (1 << c_shift);
                        end
                    end

                    // 마지막 결과까지 메모리가 받아야 타일이 끝난다
                    if (out_done) begin
                        if (last_tile) begin
                            state <= ST_DONE;
                        end else begin
                            // 다음 타일: j를 먼저 늘리고, 행 끝이면 i로 넘어간다
                            if (j0 + COLS < n_r) begin
                                j0 <= j0 + COLS;
                            end else begin
                                j0 <= 16'd0;
                                i0 <= i0 + ROWS;
                            end
                            state <= ST_SETUP;
                        end
                    end
                end

                ST_DONE: begin
                    state <= ST_IDLE;
                end

                default: begin
                    state <= ST_IDLE;
                end
            endcase
        end
    end

    assign busy = (state != ST_IDLE);
    assign done = (state == ST_DONE);

endmodule
