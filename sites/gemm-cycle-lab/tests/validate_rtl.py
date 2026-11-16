"""Compare every cycle of the browser model with Icarus RTL simulation.

Usage: python sites/gemm-cycle-lab/tests/validate_rtl.py --node PATH_TO_NODE
Only temporary files are created; the user's RTL and test benches are untouched.
"""
import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SITE = Path(__file__).resolve().parents[1]


def run(cmd, cwd=None):
    p = subprocess.run([str(v) for v in cmd], cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if p.returncode:
        raise RuntimeError(p.stdout + p.stderr)
    return p.stdout


def tb(c, n):
    return f"""
`timescale 1ns/1ps
module trace_tb;
localparam R={c['rows']}, C={c['cols']}, W={c['width']}, L={c['latency']}, N={n};
reg clk=0; always #5 clk=~clk;
reg rst_n=0,start=0,rd_ready=1,wr_ready=1;
wire rv,rspv,wv,busy,done;
wire [15:0] ra,wa; wire [31:0] wd;wire [W*8-1:0] rspd;
reg [7:0] mem [0:65535];reg [1:0] ready_bits [0:N-1];
reg vp [0:L-1];reg [W*8-1:0] dp [0:L-1];integer i,j,cyc,r,col;
gemm_core #(.ROWS(R),.COLS(C),.K_MAX(64),.AW(16),.RD_BYTES(W)) dut (
.clk(clk),.rst_n(rst_n),.start(start),.m_len(16'd{c['m']}),.n_len(16'd{c['n']}),.k_len(16'd{c['k']}),
.base_a(16'd{c['baseA']}),.base_b(16'd{c['baseB']}),.base_c(16'd{c['baseC']}),.busy(busy),.done(done),
.rd_req_valid(rv),.rd_req_ready(rd_ready),.rd_req_addr(ra),.rd_rsp_valid(rspv),.rd_rsp_data(rspd),
.wr_valid(wv),.wr_ready(wr_ready),.wr_addr(wa),.wr_data(wd));
assign rspv=vp[L-1];assign rspd=dp[L-1];
always @(posedge clk) begin
if(!rst_n)begin for(i=0;i<L;i=i+1)vp[i]<=0;end
else begin
vp[0]<=rv&&rd_ready;
for(j=0;j<W;j=j+1)dp[0][j*8+:8]<=mem[ra+j];
for(i=1;i<L;i=i+1)begin vp[i]<=vp[i-1];dp[i]<=dp[i-1];end
end
end
initial begin
$readmemh("mem.hex",mem);$readmemh("ready.hex",ready_bits);
repeat(2)@(negedge clk);rst_n=1;
for(cyc=0;cyc<N;cyc=cyc+1)begin
start=(cyc==0);rd_ready=ready_bits[cyc][0];wr_ready=ready_bits[cyc][1];
@(posedge clk);
$write("P,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",cyc,dut.state,dut.t,dut.i0,dut.j0,rv,rd_ready,ra,rspv,dut.req_finished,dut.rsp_finished,dut.rsp_phase_b,dut.rsp_lane,dut.rsp_k,dut.rsp_cnt,wv,wr_ready,wa,$signed(wd));
#1;
for(r=0;r<R;r=r+1)for(col=0;col<C;col=col+1)$write(",%0d",$signed(dut.acc_out[(r*C+col)*32+:32]));
for(r=0;r<R;r=r+1)$write(",%0d,%0d",dut.a_valid[r],$signed(dut.a_rd_data[r*8+:8]));
for(col=0;col<C;col=col+1)$write(",%0d,%0d",dut.b_valid[col],$signed(dut.b_rd_data[col*8+:8]));
$display("");@(negedge clk);
end
$finish;
end
endmodule
"""


def validate(node):
    code = "const s=require(process.argv[1]);const ts=s.presets.map(p=>({id:p.id,trace:s.makeTrace(p.config)}));ts.push({id:'wide-signed-partial-stall',trace:s.makeTrace({rows:3,cols:2,m:4,n:3,k:7,width:4,latency:4,stall:47,negative:true})});console.log(JSON.stringify(ts));"
    traces = json.loads(run([node, '-e', code, SITE / 'dist' / 'sim.js']))
    states = {v: i for i, v in enumerate(['IDLE', 'SETUP', 'LOAD', 'COMPUTE', 'STORE', 'DONE'])}
    checked = 0
    with tempfile.TemporaryDirectory(prefix='gemm_trace_') as d:
        work = Path(d)
        for item in traces:
            trace = item['trace']
            c = trace['config']
            mem = [0] * 65536
            for r, row in enumerate(trace['A']):
                for k, v in enumerate(row):
                    mem[c['baseA'] + r*c['k'] + k] = v & 255
            for k, row in enumerate(trace['B']):
                for col, v in enumerate(row):
                    mem[c['baseB'] + col*c['k'] + k] = v & 255
            (work / 'mem.hex').write_text('\n'.join(f'{v:02x}' for v in mem))
            (work / 'ready.hex').write_text('\n'.join(str(int(f['req']['ready']) + 2*int(f['store']['ready'])) for f in trace['frames']))
            (work / 'trace_tb.v').write_text(tb(c, len(trace['frames'])))
            rtl = [ROOT / 'RTL' / (name + '.v') for name in ['gemm_core', 'load_seq', 'edge_feeder', 'bank_buffer', 'systolic_array', 'PE']]
            run(['iverilog', '-g2005', '-s', 'trace_tb', '-o', work / 'sim', work / 'trace_tb.v', *rtl], work)
            lines = [line for line in run(['vvp', work / 'sim'], work).splitlines() if line.startswith('P,')]
            assert len(lines) == len(trace['frames'])
            for line, f in zip(lines, trace['frames']):
                vals = line.split(',')[1:]
                # Reset metadata has zero K until the start edge, so do not compare
                # inactive sequencer cnt in the initial IDLE frame.
                expect = [f['cycle'], states[f['state']], f['t'], f['i0'], f['j0'], int(f['req']['valid']), int(f['req']['ready']), f['req']['addr'], int(f['rsp']['valid']), int(f['reqSeq']['finished']), int(f['rspSeq']['finished']), int(f['rspSeq']['phase_b']), f['rspSeq']['lane'], f['rspSeq']['k'], f['rspSeq']['cnt'], int(f['store']['valid']), int(f['store']['ready']), f['store']['addr'], f['store']['data']]
                for i, expected in enumerate(expect):
                    if i == 14 and f['cycle'] == 0:
                        continue
                    assert int(vals[i]) == expected, (item['id'], f['cycle'], 'scalar', i, vals[i], expected)
                offset = len(expect)
                for p in f['pes']:
                    assert int(vals[offset]) == p['after'], (item['id'], f['cycle'], 'acc', p)
                    offset += 1
                for edge in f['outA'] + f['outB']:
                    assert int(vals[offset]) == int(edge['valid'])
                    if edge['valid']:
                        assert int(vals[offset+1]) == edge['data'], (item['id'], f['cycle'], 'edge', vals[offset+1], edge)
                    offset += 2
                checked += 1
            print(f"PASS {item['id']}: {len(lines)} frames; C, MAC count and busy cycles match")
    print(f'PASS {len(traces)} scenarios, {checked} rising edges compared with current RTL')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--node', default=shutil.which('node') or str(Path.home() / 'AppData/Local/Programs/cursor/resources/app/resources/helpers/node.exe'))
    validate(parser.parse_args().node)
