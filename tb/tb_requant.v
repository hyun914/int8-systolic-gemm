`timescale 1ns/1ps

module tb_requant;
    parameter NUM = 1;           // vector 수 (script에서 정함)
    reg [63:0] vec[0:NUM-1];     // acc(32) mult(16) shift(8) ans(8)

    reg signed [31:0] acc_in;
    reg signed [15:0] mult;
    reg        [4:0]  shift;
    reg signed [7:0] expected;
    wire signed[7:0] q_out;

    reg clk = 1'b0;
    always #5 clk = ~clk;

    integer i, failed;

    requant #(.MULT_W(16))
    dut(
        .clk(clk),
        .en(1'b1),
        .acc_in(acc_in),
        .mult(mult),
        .shift(shift),
        .q_out(q_out)
    );

    initial begin
        $readmemh("build/requant_vec.hex", vec);
        if(^vec[NUM-1] === 1'bx)
            $fatal(1, "FAIL: vector file not loaded");

        failed = 0;
        for (i=0; i<NUM; i=i+1) begin
            acc_in   = vec[i][63:32]; // acc(32)
            mult     = vec[i][31:16]; // mult(16)
            shift    = vec[i][12:8] ;
            expected = vec[i][7:0];
            @(posedge clk);          // 곱셈 결과가 register에 담기는 클럭
            #1;
            if(q_out !== expected) begin
                failed = failed + 1;
                if (failed <= 5)
                    $display("FAIL acc=%0d, mult=%0d, shift=%0d : q=%0d expected=%0d",
                             acc_in, mult, shift, q_out, expected);
            end
        end
                if (failed == 0)
                    $display("PASS: %0d vectors", NUM);
                else
                    $display("FAIL: %0d / %0d vectors", failed, NUM);
            $finish;
        end
    endmodule