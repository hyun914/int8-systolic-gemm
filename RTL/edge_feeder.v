`timescale 1ns/1ps

module edge_feeder #(
    parameter NLANE = 4,                     // lane 수 (A쪽 ROWS, B쪽 COLS)
    parameter AW    = 6                      // bank 안 주소 폭
)(
    input  wire                clk,
    input  wire                rst_n,
    input  wire                active,       // COMPUTE 상태일 때 1
    input  wire [15:0]         t,            // COMPUTE 시작부터 센 사이클 번호 (A, B 공용)
    input  wire [15:0]         k_len,        // K
    input  wire [15:0]         lanes_valid,  // 유효 lane 수 (A쪽 rows_valid, B쪽 cols_valid)

    output wire [NLANE*AW-1:0] rd_addr,      // lane i의 bank 읽기 주소 = rd_addr[i*AW +: AW]
    output wire [NLANE-1:0]    valid_out     // bank 데이터와 같은 사이클에 맞춘 valid
);

    genvar i;
    generate
        for (i = 0; i < NLANE; i = i + 1) begin : g_lane
            wire [15:0] k        = t - i;    // 이 lane이 이번 사이클에 읽을 칸 (i사이클 늦게 출발)
            // 이 lane이 지금 진짜 데이터를 보낼 차례인가: COMPUTE 중, 출발함, K개 안 끝남, 실제 있는 lane
            wire        in_range = active && (t >= i) && (k < k_len) && (i < lanes_valid);
            reg         valid_q;

            assign rd_addr[i*AW +: AW] = in_range ? k[AW-1:0] : {AW{1'b0}};

            always @(posedge clk) begin
                if (!rst_n)
                    valid_q <= 1'b0;
                else
                    valid_q <= in_range;
            end

            assign valid_out[i] = valid_q;
        end
    endgenerate

endmodule
