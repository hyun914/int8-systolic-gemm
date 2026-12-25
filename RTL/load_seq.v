`timescale 1ns/1ps

// load_seq.
// LOAD: MEM->BANK 사이에 존재하는 hw module
// 몇 번째 바이트를 옮길 차례인지 세는 카운터
// 메모리 몇 번 칸에서 읽어올지, 몇 번 bank의 몇 번째 칸에 넣을지.

module load_seq #(
    parameter AW = 16,
    parameter W  = 1                  // 메모리 읽기 beat 하나의 바이트 수
)(
    input  wire          clk,
    input  wire          rst_n,
    input  wire          init,        // 타일 시작: 첫 beat로 되돌린다
    input  wire          step,        // 1이면 이번 사이클이 끝날 때 다음 beat로
    input  wire [15:0]   rows_valid,
    input  wire [15:0]   cols_valid,
    input  wire [15:0]   k_len,       // K
    input  wire [AW-1:0] a_start,     // A[i0][0]의 주소
    input  wire [AW-1:0] b_start,     // B[0][j0]의 주소 (전치 배치에서 j0열의 시작)
    output reg           phase_b,     // 0: A 단계, 1: B 단계
    output reg  [15:0]   lane,        // bank 번호 (A 단계 r, B 단계 c). 필요한 폭은 log2(max(ROWS, COLS))비트 (README 7.1절)
    output reg  [15:0]   k,           // 이 beat의 첫 칸 번호 0 .. K-1. 필요한 폭은 log2(K_MAX)비트 (README 7.1절)
    output wire [15:0]   cnt,         // 이 beat에서 쓸모 있는 바이트 수 1 .. W
    output reg  [AW-1:0] addr,
    output reg           finished
);

    wire [15:0] k_left    = k_len - k;                       // 이 행(열)에 남은 원소 수
    wire        last_k    = (k_left <= W);                   // 이 beat가 이 행(열)의 마지막
    // 현재 lane이 이번 단계의 마지막 유효 bank인지 판단한다. lane 번호는 0부터 시작한다.
    // phase_b=0(A): 마지막 행은 rows_valid-1, phase_b=1(B): 마지막 열은 cols_valid-1.
    // 이 lane의 마지막 beat까지 처리하면 A 단계는 B로 넘어가고, B 단계는 finished=1이 된다.
    wire        last_lane = phase_b ? (lane == cols_valid - 1) : (lane == rows_valid - 1);

    // 이번 beat에서 bank에 실제로 쓸 바이트 수 = min(W, k_left).
    // 마지막 beat는 남은 k_left개만 쓰고, 그 전 beat는 W개를 모두 쓴다.
    // 예: K=5, W=4일 때 k=4이면 cnt=1. 코어는 나머지 3바이트를 쓰지 않도록 mask를 만든다.
    assign cnt = last_k ? k_left : W;

    always @(posedge clk) begin
        if (!rst_n) begin
            phase_b  <= 1'b0;
            lane     <= 16'd0;
            k        <= 16'd0;
            addr     <= {AW{1'b0}};
            finished <= 1'b1;
        end else if (init) begin
            phase_b  <= 1'b0;
            lane     <= 16'd0;
            k        <= 16'd0;
            addr     <= a_start;
            finished <= 1'b0;
        end else if (step && !finished) begin
            if (!last_k) begin
                // 같은 행(A) 또는 같은 열(B) 안: 다음 beat
                k    <= k + W;
                addr <= addr + W;
            end else if (!last_lane) begin
                // 다음 행(A) 또는 다음 열(B): 남은 원소 바로 뒤에서 이어진다
                k    <= 16'd0;
                lane <= lane + 1'b1;
                addr <= addr + k_left;
            end else if (!phase_b) begin
                // A 타일 끝: B 단계로 넘어간다
                phase_b <= 1'b1;
                lane    <= 16'd0;
                k       <= 16'd0;
                addr    <= b_start;
            end else begin
                finished <= 1'b1;
            end
        end
    end

endmodule
