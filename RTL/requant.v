`timescale 1ns/1ps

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
