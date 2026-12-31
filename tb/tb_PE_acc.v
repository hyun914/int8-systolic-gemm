`timescale 1ns/1ps

// PE 누산기 폭(ACC_W) 확인.
//   K_LEN번 누산을 여러 번 반복해 32비트 정답과 비교한다. 처음 3회는 끝값, 나머지는 임의 값이다.
//   ACC_W를 21로 줄이면 -128 x -128을 64번 누산하는 경우가 실패해야 한다.
//   iverilog -g2005 -Ptb_PE_acc.ACC_W=21 -o build/sim_pe_acc tb/tb_PE_acc.v RTL/PE.v
module tb_PE_acc;
    parameter ACC_W = 22;
    parameter K_LEN = 64;
    parameter RUNS  = 2003;

    reg clk = 1'b0;
    always #5 clk = ~clk;

    reg rst_n = 1'b0;
    reg clear = 1'b0;
    reg valid = 1'b0;
    reg signed [7:0] a = 8'sd0;
    reg signed [7:0] b = 8'sd0;
    wire signed [ACC_W-1:0] acc;

    PE #(.ACC_W(ACC_W)) dut (
        .clk(clk), .rst_n(rst_n), .clear(clear),
        .a_in(a), .b_in(b), .a_valid_in(valid), .b_valid_in(valid),
        .a_out(), .b_out(), .a_valid_out(), .b_valid_out(),
        .acc_out(acc)
    );

    integer n, i, sum, failed, seed;

    initial begin
        seed   = 3;
        failed = 0;
        repeat (2) @(negedge clk);
        rst_n = 1'b1;
        for (n = 0; n < RUNS; n = n + 1) begin
            clear = 1'b1; valid = 1'b0;
            @(negedge clk);
            clear = 1'b0; valid = 1'b1;
            sum = 0;
            for (i = 0; i < K_LEN; i = i + 1) begin
                case (n)
                    0:       begin a = -8'sd128; b = -8'sd128; end
                    1:       begin a = -8'sd128; b =  8'sd127; end
                    2:       begin a =  8'sd127; b =  8'sd127; end
                    default: begin a = $random(seed); b = $random(seed); end
                endcase
                sum = sum + a * b;
                @(negedge clk);
            end
            if (acc !== sum) begin
                failed = failed + 1;
                if (failed <= 3)
                    $display("FAIL run %0d: acc=%0d expected=%0d", n, acc, sum);
            end
        end
        if (failed == 0) $display("PASS: ACC_W=%0d, %0d runs x %0d", ACC_W, RUNS, K_LEN);
        else             $display("FAIL: ACC_W=%0d, %0d / %0d runs", ACC_W, failed, RUNS);
        $finish;
    end
endmodule
