# INT8 Systolic GEMM Core

A Verilog hardware block for the matrix multiplications that dominate LLM inference, taken from RTL design through verification, synthesis, placement, and routing of the 4x4 core.

*Personal project, Oct 2026 to present*

## 1. Summary

- **Target:** INT8 matrix multiplication in the linear layers (Q/K/V/O, FFN) of on-device LLM inference
- **Question:** If we add more PEs, does the core get proportionally faster, both when the LLM reads a prompt and when it writes an answer?
- **Answer:** No. Loading and storing data do not scale with the PE count, and the gain is smallest when the LLM writes one token at a time.

| Change | Baseline | Speedup (prefill) | Speedup (decode) | Area |
|---|---|---|---|---|
| **4x** PEs (4x4 → 8x8, 1-byte read) | 4x4, 1-byte read | 2.06x | **1.20x** | 2.35x |
| **16x** read width (1 → 16 bytes, 4x4) | 4x4, 1-byte read | **4.87x** | 4.00x | **1.00x** |

The first 16-byte version used 1.60x area. Reorganizing the buffers cut it by **37%**. Sizing the accumulators to 22 bits later cut the 8x8 core by another **15%**.

*Synthetic workloads shaped like LLM prefill and decode (see section 2), RTL simulation with ideal memory. Area after placement.*

**Tools:** Icarus Verilog 12 (simulation), Verilator (lint), Yosys (synthesis), OpenROAD (placement, clock tree, routing), OpenSTA (timing), Sky130 HD library

## 2. Motivation and Test Setup

### Which operation this core targets

After training, the weights of an LLM are fixed. Most of its computation is then the same operation: multiplying token data by a fixed weight matrix. This happens in two places in every layer.

- **Attention block:** Q, K, V and O projections
- **FFN block:** the layers that widen and narrow the data

The core computes `C = A x B`, where A (M x K) is the token data and B (K x N) is the weight matrix. Because the weights are fixed, they can be converted to INT8 before inference.

### Why two input shapes

An LLM runs this operation in two phases, and the number of tokens processed at once (M) is different.

| Phase | What the LLM does | M | Test input (M, N, K) |
|---|---|---|---|
| Prefill | Reads the whole prompt at once | many | (32, 64, 64) |
| Decode | Writes the answer one token at a time | 1 | (1, 64, 64) |

An on-device LLM usually serves one user, so M stays at 1 during decode. The weight size is the same in both tests, so any difference comes from the number of tokens.

A third input, (7, 13, 29), is not an AI workload. It checks tiles that do not fill the array.

### What each test asks

| Variable | Values | Question |
|---|---|---|
| Array size | 4x4, 8x8 | Do more PEs help when there are many tokens, or only one? |
| Read width | 1 to 16 bytes | Is the core waiting for data? |
| Read latency | 1 to 16 cycles | Can the core keep sending reads while it waits? |

## 3. Architecture

![GEMM core FSM and architecture](images/architecture.png)

Each result leaves the array as a 22-bit sum. `int8_en` selects whether it is sign-extended and written as INT32, or converted to INT8 by `requant` first.

The core splits the output C into tiles of the array size. For each tile it runs LOAD → COMPUTE → STORE in order.

| Block | Role |
|---|---|
| `load_seq` | Generates the read order for A and B |
| `bank_buffer` | Holds one tile of A (per row) and B (per column) |
| `edge_feeder` | Delays each row and column so matching values meet in the same PE |
| `systolic_array`, `PE` | INT8 multiply, 22-bit accumulate |
| `requant` | Scales, rounds and clamps a sum to INT8 before the write |
| `gemm_core` | State machine, tile control, result write |

**Output-stationary dataflow**

- Benefit: The wide sums stay inside each PE. Only INT8 data moves between PEs, and no separate accumulator memory is needed.
- Cost in this core: A and B are read again for every tile.
- Alternative: a weight-stationary array keeps B in the PEs and reuses it for many tokens, which can suit prefill. It needs extra storage for partial sums, and in decode each loaded weight is used only once.

**Accumulator width:** The worst-case sum is (-128) x (-128) x 64 = 2^20, which needs 22 bits. The width is derived from the maximum K (`16 + log2(K_MAX)`), so it cannot overflow for K ≤ 64.

**Output format:** Each command selects INT32 or INT8 output. INT8 output writes 4x less data. The cycle count is the same, because one result is still written per cycle.

## 4. Analysis

### Why 4x PEs is not 4x faster

Prefill-shaped input, 16-byte read width, in cycles:

| Stage | 4x4 | 8x8 | Speedup |
|---|---|---|---|
| LOAD | 4,352 | 2,112 | 2.06x |
| COMPUTE | 9,088 | 2,528 | 3.59x |
| STORE | 2,304 | 2,112 | 1.09x |
| Total (with control) | 15,873 | 6,785 | **2.34x** |

- **LOAD:** Each tile reads 2x more rows and columns, but there are 4x fewer tiles. Total reads drop by half.
- **COMPUTE:** Close to 4x. A larger array takes longer to fill and drain.
- **STORE:** One result is written per cycle, and the size of C does not change. Each tile adds 2 cycles for the pipeline registers, so fewer tiles save a little.

With a 1-byte read path, LOAD takes 85% of the cycles on the 4x4 array, so 4x PEs gives only 2.06x.

### Decode-shaped input

4x PEs gives only 1.20x at a 1-byte read width and 1.56x at 16 bytes, for two reasons.

- **Idle PEs:** With one token, only one row of the array works. Going from 4x4 to 8x8 raises the working PEs from 4 to 8, not from 16 to 64.
- **Same weights to read:** All of B must be read even for one token. Total reads drop only from 5,120 to 4,608 bytes.

### Read latency

Raising the read latency from 1 to 16 cycles adds only 2.5% to the total (77,313 → 79,233 cycles, prefill, 4x4, 1-byte read). The core sends a new read every cycle without waiting for the previous one. Two `load_seq` counters track requests and responses separately.

### Reducing the area cost of a wide read path

- **Problem:** The first 16-byte version used 1.60x the area of the 1-byte version.
- **Cause:** Each buffer byte could be written from any of the 16 input positions, which needs large selection logic.
- **Fix:** Buffers were reorganized into 16-byte words, so each byte has one fixed input position.
- **Result:** Area dropped by 37%, to 1.01x of the 1-byte version. Cycle counts did not change.

These areas were measured before `requant` was added. With the current core the ratio is 1.00x.

### Pipelining the STORE path

- **Problem:** Adding `requant` put result selection, a 32x16 multiply, rounding, shift and clamp in one cycle. The 8x8 core missed the 10 ns clock by 3.99 ns.
- **Fix:** Two pipeline registers split the path into three stages: select, multiply, then round, shift and clamp. When memory is not ready, each stage holds its value.
- **Cost:** 2 more cycles per tile (under 1% on the 8x8, 1-byte prefill test).

| Version (1-byte read) | 4x4 slack | 8x8 slack |
|---|---|---|
| No pipeline register | -2.71 ns | -3.99 ns |
| Register after the multiply | +0.16 ns | -0.55 ns |
| Same register, multiplier also split in two | +0.45 ns | -0.05 ns |
| **Registers after select and after multiply (used)** | **+0.80 ns** | **+0.89 ns** |

Splitting the multiplier was not enough, because selecting one of 64 results still shared a cycle with it.

These slacks were measured with 32-bit accumulators, before the change below.

The figure shows the clock period that each flip-flop or output port needs. Both versions are 8x8 cores with 22-bit accumulators, synthesized for a 5 ns target and measured after placement at the typical corner. Neither meets 5 ns, so the figure shows where each part reaches its limit. The "before" version is the current core with the two registers removed.

![Clock period needed by each endpoint, before and after the STORE registers](images/period_distribution.png)

- **Before:** Only 8 of 11,136 endpoints, the INT8 result bits, need more than 7 ns. They limit the whole core to 66 MHz.
- **After:** Every endpoint needs 6.9 ns or less, so the limit rises to 145 MHz.
- **Why 15.2 ns here but 3.99 ns over 10 ns in the table:** The output delay is 20% of the clock period, so it grows with the period. The 11.99 ns path in the table needs 11.99 / 0.8 = 15.0 ns. The rest comes from the different accumulator width and clock target.
- **Why stop here:** Tile control, buffer reads, the multiply and the PEs now need 6.0 to 6.2 ns. Splitting the slowest path again would gain only about 10%.

The path data and the scripts behind the figure are in `analysis/period/`.

### Sizing the accumulator

- **Problem:** Each PE kept its sum in 32 bits, but 22 bits are enough for K ≤ 64.
- **First result:** With 22-bit accumulators each PE became 25% smaller, but the control and STORE logic of the 8x8 core grew by 58%.
- **Cause:** The result was cut out of one long vector at `index * 22`. Because 22 is not a power of two, Yosys built a general shifter instead of a multiplexer.
- **Fix:** The vector is first split into one word per PE, and the index selects a word. Results and cycle counts did not change.

| Area after placement (1-byte read) | 4x4 | 8x8 |
|---|---|---|
| 32-bit accumulators | 345,035 um² | 848,743 um² |
| 22-bit, select by bit position | 320,840 um² (-7.0%) | 777,016 um² (-8.5%) |
| **22-bit, select by word (used)** | **306,787 um² (-11.1%)** | **719,948 um² (-15.2%)** |

Simulation and lint passed in both versions. The problem was visible only in the area of each module.

## 5. Verification and Implementation

### Verification

- Results are compared with a Python reference model.
- Every measured cycle count matches the cycle model exactly.
- Tested on 2x3, 4x4 and 8x8 cores, with read latency 1 to 16, read width 1 to 16 bytes, and random memory stalls.
- Bugs were injected on purpose to check that the testbenches catch them.
- Verilator lint reports no new warnings. Reviewed warnings are listed with a reason in `scripts/lint_waiver.vlt`.

### Timing

**After placement, 10 ns (100 MHz), typical corner:** All four configurations (4x4 and 8x8, 1-byte and 16-byte read) met setup. The worst slack was 0.37 ns, on the round, shift and clamp stage of the 4x4, 1-byte version.

**After routing, 20 ns (50 MHz), three corners:** The 4x4, 1-byte core was also taken through clock tree and routing.

| Worst slack | Slow (100C, 1.60 V) | Typical (25C, 1.80 V) | Fast (-40C, 1.95 V) |
|---|---|---|---|
| Setup | +0.07 ns | +7.75 ns | +10.83 ns |
| Hold | +0.90 ns | +0.43 ns | +0.27 ns |

The tightest path ends at an output port. The worst slow-corner setup slack between flip-flops is +3.78 ns.

There were no setup, hold, slew, capacitance, DRC or antenna violations.

- **Problem:** In the first routed version, the result output missed setup by 1.99 ns at the slow corner.
- **Cause:** The output constraint assumes an ideal clock, but the clock tree delays the core's clock by about 1.8 ns. With that delay included on both sides, the path was still 0.24 ns too slow.
- **Fix:** The first run was optimized for the typical corner only. Optimizing for all three corners from floorplan to routing, with a 10% margin on slew and capacitance, removed the violations with 0.9% more area. The RTL and the constraints did not change.

## 6. Limitations and Next Steps

- Workloads are small synthetic matrices, not a full LLM.
- Speedups assume ideal memory. The cost of external memory is not included.
- K is limited to 64. There is no K splitting, double buffering or AXI interface.
- INT8 output uses one scale per command. Per-channel scales are not supported.
- Only the 4x4, 1-byte core at 20 ns was routed and checked at three corners. The check used one wire RC condition and no clock uncertainty, so the 0.07 ns slack on the output path leaves no room for clock jitter.
- The 10 ns results are for setup after placement at the typical corner. At the slow corner, the 8x8, 1-byte core missed 10 ns by 8.38 ns.
- Buffers are flip-flops, not SRAM. Power was not analyzed.

**Next steps** (8x8, 16-byte read, prefill; estimated with the cycle model, not measured)

- Write four INT8 results per cycle instead of one: about 1.3x faster.
- Keep A in the buffer across tiles that use the same rows: about 1.15x faster.

## 7. How to Run

Requires Icarus Verilog 12 and Python 3.

```bash
python scripts/run_array_tests.py
python scripts/run_core_tests.py
python scripts/run_core_tests.py --lat 3 --width 8 --stall 25
python scripts/run_core_tests.py --int8
python scripts/run_requant_tests.py
```

Lint, area and timing (need Docker; synthesis takes about 30 minutes, routing about 2 hours):

```bash
python scripts/run_lint.py
python scripts/run_synth.py
python scripts/run_route.py
```
