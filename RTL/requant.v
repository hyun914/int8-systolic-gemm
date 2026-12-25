`timescale 1ns/1ps

// requant : INT32 누산값 하나를 INT8로 줄이는 조합 회로
//
// q_out = clamp((acc_in * mult + 2^(shift-1)) >>> shift, -128, 127)
// scale = mult / 2^shift이고, 2^(shift-1)은 반올림용이다 (shift = 0이면 더하지 않는다).
// MULT_W가 크면 scale 오차가 줄고 곱셈기가 커진다 (비트 폭 근거는 README 7.9절).
module requant #(
    parameter MULT_W = 16
)(
    input wire signed [31:0] acc_in,
    input wire signed [MULT_W-1:0] mult,
    input wire        [4:0]  shift,
    output wire signed [7:0] q_out
);

    localparam PW = 32 + MULT_W;
    wire signed [PW-1:0] product;
    wire signed [31:0] rounding;         // signed여야 한다. unsigned면 식 전체가 unsigned가 된다
    wire signed [PW-1:0] scaled;         // shift = 0이면 product의 크기가 그대로 남는다

    assign product  = acc_in * mult;
    assign rounding = (shift == 5'd0) ? 32'sd0 : (32'sd1 <<<(shift - 5'd1));
    assign scaled   = (product+rounding) >>> shift;

    assign q_out = (scaled > 48'sd127)  ? 8'h7F:
                   (scaled < -48'sd128) ? 8'h80:
                   scaled[7:0];
endmodule
