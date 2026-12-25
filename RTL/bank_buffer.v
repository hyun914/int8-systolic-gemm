`timescale 1ns/1ps

module bank_buffer #(
    parameter NBANK = 4,                // bank 수 (A쪽 ROWS, B쪽 COLS)
    parameter DEPTH = 64,               // bank 하나의 칸(바이트) 수 = K_MAX
    parameter AW    = 6,                // bank 안 칸 주소 폭 = log2(DEPTH)
    parameter WB    = 1                 // word 하나의 바이트 수 = 메모리 beat 바이트 수 W
)(
    input  wire                 clk,

    input  wire [NBANK-1:0]     wr_en,   // bank b에 쓰기 = wr_en[b] (one-hot, 코어가 디코딩해서 준다)
    input  wire [AW-$clog2(WB)-1:0] wr_word, // 쓸 word 번호 = 첫 칸 번호 / WB (모든 bank 공유)
    input  wire [WB-1:0]        wr_mask, // wr_mask[j] = 1이면 word 안 바이트 j를 쓴다
    input  wire [WB*8-1:0]      wr_data, // word 안 바이트 j에 쓸 값 = wr_data[j*8 +: 8] (모든 bank 공유)

    input  wire [NBANK*AW-1:0]  rd_addr, // bank b의 읽기 칸 주소 = rd_addr[b*AW +: AW]
    output wire [NBANK*8-1:0]   rd_data  // bank b의 읽기 데이터 = rd_data[b*8 +: 8]
);

    localparam LW    = $clog2(WB);      // word 안 바이트 번호 폭
    localparam WORDS = DEPTH / WB;      // bank 하나의 word 수

    // bank를 NBANK벌 만든다. 모든 bank가 같은 posedge에 각자 동작한다.
    genvar b;
    generate
        for (b = 0; b < NBANK; b = b + 1) begin : g_bank
            reg  [WB*8-1:0] bank_mem [0:WORDS-1];  // bank 본체: WB바이트 word WORDS개
            reg  [7:0]      rdata;                 // 읽기 출력 레지스터 (동기식 읽기 1사이클)
            wire [AW-1:0]   ra    = rd_addr[b*AW +: AW];
            wire [WB*8-1:0] rword = bank_mem[ra >> LW];   // 칸 ra가 들어 있는 word
            integer         j;

            always @(posedge clk) begin
                if (wr_en[b])                // 이 bank 차례일 때만 쓴다
                    for (j = 0; j < WB; j = j + 1)
                        if (wr_mask[j])
                            bank_mem[wr_word][j*8 +: 8] <= wr_data[j*8 +: 8];
                rdata <= rword[(ra % WB)*8 +: 8]; // 매 사이클 자기 주소로 읽는다. 쓸모없는 값은 valid=0으로 무시된다
            end

            assign rd_data[b*8 +: 8] = rdata;
        end
    endgenerate

endmodule
