`timescale 1ns/1ps



module gemm_core #(
    parameter ROWS     = 4,            // PE array ROW: bank A 갯수
    parameter COLS     = 4,            // PE array COL: bank B 갯수
    parameter K_MAX    = 64,           // (M, K) x (K, N), 지원하는 K의 최댓값 (= bank 하나의 칸 수)
    parameter AW       = 16,           // Memory address bit. 2^16 = 64KB
    parameter MULT_W   = 16,           // requant mult bit 수
    parameter RD_BYTES = 1             // MEM -> Bank 이동하는 데이터 단위 (byte)
)

/*
    gemm_core가 바깥과 연결되는 wire 목록
*/
(
    input  wire          clk,
    input  wire          rst_n,

    input  wire          start,         // core가 IDLE일 때 1cycle 동안 start==1이면 시작
    input  wire [15:0]   m_len,         // 결과 C의 행
    input  wire [15:0]   n_len,         // 결과 C의 열
    input  wire [15:0]   k_len,         // 이번 계산의 K (<= KMAX)
    input  wire [AW-1:0] base_a,        // A Memory base address (100)
    input  wire [AW-1:0] base_b,        // B Memory base address (200)
    input  wire [AW-1:0] base_c,        // C를 저장할 Memory base address (1000)

    input  wire          int8_en,       // 1: INT8, 0: IN32
    input  wire signed [MULT_W-1:0] mult, 
    input  wire [4:0]    shift,
    output wire          busy,          // Core -> TB (IDLE일 때 0, 아니면 1)
    output wire          done,          // C의 결과를 메모리에 쓴 뒤, 1로 변하고 다음 사이클에서 끝



// External Memory (메모리와 주고받는 신호들 모음)
    // read
        // request
    input  wire                  rd_req_ready,  // core가 데이터 읽기 요청 받을 준비 READY (MEM
    output wire                  rd_req_valid,  // 데이터 읽기 요청 (core->MEM)
    output wire [AW-1:0]         rd_req_addr,   // 읽을 데이터의 a
        // response
    input  wire                  rd_rsp_valid,  // 요청한 데이터 도착 여부
    input  wire [RD_BYTES*8-1:0] rd_rsp_data,   // 도착한 데이터

    // write
    input  wire          wr_ready,              // 쓸 준비

    output wire          wr_valid,              // 쓰기 요청
    output wire [AW-1:0] wr_addr,               // 쓸 메모리 주소 위치
    output wire [31:0]   wr_data,               // 쓸 데이터
    output wire [3:0]    wr_strb                // 4byte 중 실제로 쓸 byte 표시
);



    localparam BAW = $clog2(K_MAX);             // bank 칸 번호를 나타내는 비트 수
    localparam LW  = $clog2(RD_BYTES);          // W= 1일 때, 한 번에 읽은 바이트들을 구분하는 번호의 비트 수


    // Core의 상태 (IDLE-SETUP-LOAD-Compute-Store-Done)
    localparam [2:0] ST_IDLE    = 3'd0,             // 명령 기다리는 단계. start=1이 되면 입력값 reg에 복사하고 다음 cycle에 SETUP으로 감
                     ST_SETUP   = 3'd1,             // load_seq 초기화, PE 누산값 0 (1cycle)
                     ST_LOAD    = 3'd2,             // MEM -> Bank
                     ST_COMPUTE = 3'd3,             // Bank -> PE
                     ST_STORE   = 3'd4,             // C -> MEM
                     ST_DONE    = 3'd5;             // done == 1 (1cycle)
    reg [2:0]    state;                             // 위의 상태를 저장하는 reg
    reg [15:0]   m_r, n_r, k_r;                     // IDLE, start==1 일 때, m,n,k의 값을 임시 저장
    reg [AW-1:0] base_a_r, base_b_r, base_c_r;      //                      base_address 임시 저장
    reg          int8_en_r;
    reg signed [MULT_W-1:0] mult_r;
    reg [4:0]               shift_r;

    // ---
    // Tile 위치, 크기, 메모리 시작 주소 결정
    // ----
    reg [15:0] i0, j0;                      // tile 기준 C의 행/열 번호

    // 
    wire [15:0] rows_left  = m_r - i0;      // 해당 타일 기준, 실제 데이터 계산을 위해 몇 행이 남았는가  
    wire [15:0] cols_left  = n_r - j0;      // 몇 열이 남았는가?
    wire [15:0] rows_valid = (rows_left < ROWS) ? rows_left : ROWS;
    wire [15:0] cols_valid = (cols_left < COLS) ? cols_left : COLS;
    wire        last_tile  = (i0 + ROWS >= m_r) && (j0 + COLS >= n_r);

    wire [AW-1:0] a_start = base_a_r + i0 * k_r;
    wire [AW-1:0] b_start = base_b_r + j0 * k_r;
    //wire [AW-1:0] c_start = base_c_r + (i0 * n_r + j0) * 4;
    wire [1:0]    c_shift = int8_en_r ? 2'd0 : 2'd2; // 한 칸 크기 1byte
    wire [AW-1:0] c_start = base_c_r + ((i0 * n_r + j0) << c_shift);

    wire seq_init = (state == ST_SETUP);

    wire          req_fire = rd_req_valid && rd_req_ready; // req 하나가 성립하는 조건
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
    wire [15:0] rsp_cnt;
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

    localparam [ROWS-1:0] ONE_A = 1;
    localparam [COLS-1:0] ONE_B = 1;

    wire [ROWS-1:0] a_wr_en = (rsp_fire && !rsp_phase_b) ? (ONE_A << rsp_lane) : {ROWS{1'b0}};
    wire [COLS-1:0] b_wr_en = (rsp_fire &&  rsp_phase_b) ? (ONE_B << rsp_lane) : {COLS{1'b0}};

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

    reg  [15:0] t;
    wire computing = (state == ST_COMPUTE);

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

    wire [ROWS*COLS*32-1:0] acc_out;

    systolic_array #(.ROWS(ROWS), .COLS(COLS)) 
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

    reg  [15:0]   st_r, st_c;
    reg  [AW-1:0] st_addr;
    reg  [AW-1:0] st_row;

    wire st_fire = wr_valid && wr_ready;        // wr 성립 조건
    wire st_last = (st_r == rows_valid - 1) && (st_c == cols_valid - 1); 
    // 타일의 마지막 유효 원소인지 여부
    // st_r: 메모리에 쓰고 있는 PE의 행
    // st_c:          "            열

    assign wr_valid = (state == ST_STORE);
    assign wr_addr  = st_addr;                                  //내보내는 주소
    //assign wr_data  = acc_out[(st_r*COLS + st_c)*32 +: 32];   기존 32bit으로 output
    
    wire signed [31:0] st_acc = acc_out[(st_r*COLS + st_c)*32 +: 32]; //기존 output-> st_acc
    wire signed [7:0]  st_q;

    requant #(.MULT_W(MULT_W))
    u_requant (
        .acc_in(st_acc), // 기존 막 연산 끝낸 systolic array 32b. 
        .mult(mult_r),  
        .shift(shift_r),
        .q_out(st_q)
    );
    
    assign wr_strb = int8_en_r ? 4'b0001 : 4'b1111;
    assign wr_data = int8_en_r ? {24'd0, st_q} : st_acc;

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
                    if (rsp_finished) begin
                        t     <= 16'd0;
                        state <= ST_COMPUTE;
                    end
                end

                ST_COMPUTE: begin
                    t <= t + 1'b1;
                    if (t == t_last) begin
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
                            if (last_tile) begin
                                state <= ST_DONE;
                            end else begin
                                if (j0 + COLS < n_r) begin
                                    j0 <= j0 + COLS;
                                end else begin
                                    j0 <= 16'd0;
                                    i0 <= i0 + ROWS;
                                end
                                state <= ST_SETUP;
                            end
                        end else if (st_c == cols_valid - 1) begin
                            st_c    <= 16'd0;
                            st_r    <= st_r + 1'b1;
                            st_row  <= st_row + (n_r << c_shift);
                            st_addr <= st_row + (n_r << c_shift);
                        end else begin
                            st_c    <= st_c + 1'b1;
                            st_addr <= st_addr + (1 << c_shift);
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
