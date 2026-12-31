`timescale 1ns/1ps

module requant #(
    parameter MULT_W = 16,
    parameter IN_W   = 32                // 입력 폭. gemm_core는 누산기 폭을 넘긴다
)(
    input wire clk,
    input wire en,                       // 1일 때만 곱셈 결과를 새로 담는다
    input wire signed [IN_W-1:0] acc_in,
    input wire signed [MULT_W-1:0] mult,
    input wire        [4:0]  shift,
    output wire signed [7:0] q_out
);

    localparam PW = IN_W + MULT_W;
    reg  signed [PW-1:0] product;        // pipeline register: 곱셈과 반올림을 다른 클럭으로 나눈다
    wire signed [PW-1:0] rounding;       // signed여야 한다. unsigned면 식 전체가 unsigned가 된다
    wire signed [PW-1:0] scaled;         // shift = 0이면 product의 크기가 그대로 남는다

    always @(posedge clk) begin
        if (en) product <= acc_in * mult;
    end

    assign rounding = (shift == 5'd0) ? 0 : (1 <<< (shift - 5'd1));
    assign scaled   = (product+rounding) >>> shift;

    assign q_out = (scaled > 127)  ? 8'h7F:
                   (scaled < -128) ? 8'h80:
                   scaled[7:0];
endmodule
