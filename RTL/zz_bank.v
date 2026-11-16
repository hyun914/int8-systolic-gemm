`timescale 1ns/1ps

module bank_buffer(
    parameter NBANK = 4,
    parameter DEPTH = 64,
    parameter AW    = 6, // log2(64) =6
    parameter WB    = 1
)(
    input wire  clk,

    input wire [NBANK-1:0]        wr_en,   // decode 형식
    input wire [AW-$clog(WB)-1:0] wr_word, // 몇 번 word에 LOAD 중?
    input wire [WB-1:0]           wr_mask, // word () () 중에서 현재 쓰는 값. 얘도 decode
    input wire [WB*8-1:0]         wr_data, 

    input wire [NBANK*AW-1:0]     rd_addr, // bank b의 읽기 칸 주소

    output wire [NBANK*8-1:0]     rd_data  
);

    localparam LW = $clog(WB);
    localparam WORDS = DEPTH / WB; 

    // BANK 생성

    genvar b;
    generate 
        for (b=0; b < NBANK; b=b+1) begin: g_bank
            reg [WB*8-1:0] bank_mem [0:WORDS-1];
            reg [7:0]      rdata;
            
            wire[AW-1:0]   ra   = rd_addr[b*AW +: AW];
            wire[WB*8-1:0] rword= bank_mem[ra >> LW];

            integer j;
            always @(posedge clk) begin
                if (wr_en[b])
                    for (j=0; j<WB; j=j+1)
                        if (wr_mask[j])
                            bank_mem[wr_word][j*8 +: 8] <= wr_data[j*8 +:8];
                rdata <= rword[(ra%WB)*8 +: 8];
            end
            assign rd_data[b*8 +: 8] = rdata;
        end
    endgenerate
endmodule
