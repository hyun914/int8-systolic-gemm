`timescale 1ns/1ps

/*
you can control "mult" bit width -> check scale maximum error

*/



module requant #(
    parameter MULT_W = 16
)(
    input wire signed [31:0] acc_in,        // PE acc_out
    input wire signed [MULT_W-1:0] mult,    
    input wire        [4:0]  shift,         // 2^shift
    output wire signed [7:0] q_out          // quantization output. INT8
);

    localparam PW = 32 + MULT_W;
    wire signed [PW-1:0] product;    
    wire signed [31:0] rounding;    
    wire signed [PW-1:0] scaled; //if shift ==0 -> bit(product) = bit(scaled)

    assign product  = acc_in * mult;
    assign rounding = (shift == 5'd0) ? 32'sd0 : (32'sd1 <<<(shift - 5'd1));
    assign scaled   = (product+rounding) >>> shift;

    assign q_out = (scaled > 48'sd127)  ? 8'h7F:
                   (scaled < -48'sd128) ? 8'h80:
                   scaled[7:0];
endmodule