# INT8 Systolic GEMM Core

## 1. Summary

- **Target:** INT8 matrix multiplication in the linear layers (Q/K/V/O, FFN) of on-device LLM inference
- **Question:** If we add more PEs, does the core get proportionally faster?
- **Answer:** No. Loading and storing data do not scale with the PE count.

| Change | Baseline | Speedup | Area |
|---|---|---|---|
| **4x** PEs (4x4 → 8x8, 1-byte read) | 4x4, 1-byte read | 2.06x | 2.61x |
| **16x** read width (1 → 16 bytes, 4x4) | 4x4, 1-byte read | **4.93x** | **1.01x** |

The first 16-byte version used 1.60x area. Reorganizing the buffers cut it by **37%**, to 1.01x.

*Synthetic prefill-shaped workload (M, N, K) = (32, 64, 64), RTL simulation with ideal memory. Area after placement, Sky130.*

## 2. Architecture

![GEMM core FSM and architecture](images/architecture.png)

Each result leaves the array as INT32. `int8_en` selects whether it is written as is or converted to INT8 by `requant` first.

The core splits the output C into tiles of the array size. For each tile it runs LOAD → COMPUTE → STORE in order.

| Block | Role |
|---|---|
| `load_seq` | Generates the read order for A and B |
| `bank_buffer` | Holds one tile of A (per row) and B (per column) |
| `edge_feeder` | Delays each row and column so matching values meet in the same PE |
| `systolic_array`, `PE` | INT8 multiply, INT32 accumulate |
| `requant` | Scales, rounds and clamps an INT32 result to INT8 before the write |
| `gemm_core` | State machine, tile control, result write |

**Output-stationary dataflow**

- Benefit: INT32 sums stay inside each PE. Only INT8 data moves between PEs, and no separate accumulator memory is needed.
- Cost in this core: A and B are read again for every tile.

**Accumulator width:** The worst-case sum is (-128) x (-128) x 64 = 2^20, which needs 22 bits. INT32 cannot overflow for K ≤ 64.

**Output format:** Each command selects INT32 or INT8 output. INT8 output writes 4x less data. The cycle count is the same, because one result is still written per cycle.

## 3. Analysis

### Why 4x PEs is not 4x faster

Cycles at a 16-byte read width:

| Stage | 4x4 | 8x8 | Speedup |
|---|---|---|---|
| LOAD | 4,352 | 2,112 | 2.06x |
| COMPUTE | 9,088 | 2,528 | 3.59x |
| STORE | 2,048 | 2,048 | 1.00x |
| Total (with control) | 15,617 | 6,721 | **2.32x** |

- **LOAD:** Each tile reads 2x more rows and columns, but there are 4x fewer tiles. Total reads drop by half.
- **COMPUTE:** Close to 4x. A larger array takes longer to fill and drain.
- **STORE:** One result is written per cycle, and the size of C does not change.

With a 1-byte read path, LOAD takes 85% of the cycles on the 4x4 array, so 4x PEs gives only 2.06x.

### Decode-shaped input

For (1, 64, 64), only one row of the array works. 4x PEs gives 1.20x at a 1-byte read width and 1.56x at 16 bytes.

### Reducing the area cost of a wide read path

- **Problem:** The first 16-byte version used 1.60x the area of the 1-byte version.
- **Cause:** Each buffer byte could be written from any of the 16 input positions, which needs large selection logic.
- **Fix:** Buffers were reorganized into 16-byte words, so each byte has one fixed input position.
- **Result:** Area dropped by 37%, to 1.01x of the 1-byte version. Cycle counts did not change.

## 4. Verification

- Results are compared with a Python reference model.
- Every measured cycle count matches the cycle model exactly.
- Tested on 2x3, 4x4 and 8x8 cores, with read latency 1 to 16, read width 1 to 16 bytes, and random memory stalls.
- Bugs were injected on purpose to check that the testbenches catch them.

## 5. Limitations

- Workloads are small synthetic matrices, not a full LLM.
- Speedups assume ideal memory. The cost of external memory is not included.
- K is limited to 64. There is no K splitting, double buffering or AXI interface.
- INT8 output uses one scale per command. Per-channel scales are not supported.
- Area was measured before `requant` was added, so it does not include that block.
- Buffers are flip-flops, not SRAM. Results are before clock tree and routing, and power was not analyzed.

## 6. How to Run

Requires Icarus Verilog 12 and Python 3.

```bash
python scripts/run_array_tests.py
python scripts/run_core_tests.py
python scripts/run_core_tests.py --lat 3 --width 8 --stall 25
python scripts/run_core_tests.py --int8
python scripts/run_requant_tests.py
```

Area and timing (needs Docker, about 30 minutes):

```bash
python scripts/run_synth.py
```
