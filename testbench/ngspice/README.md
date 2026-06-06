# ngspice testbenches

Open-source SPICE simulations for the configurable comparator using native ngspice
behavioral sources (B-devices).

## Does ngspice use the Verilog-A model?

**Not directly.** The reference model lives in `veriloga/configurable_comparator.va` and is
used by:

- **Python** behavioral twin (`src/comparator_model/model.py`)
- **Cadence Spectre** (`testbench/spectre/*.scs`)

The **ngspice** path uses a behavioral netlist that follows the **same signal chain**
as the Verilog-A model. OpenVAF cannot compile the full Verilog-A source yet (`cross()`,
`transition()`, kickback, etc.), so ngspice does not load an OSDI shared library.

When you use `ngspice_engine.py`, the driver renders parameterized netlists into
`<output-dir>/ngspice/` and archives `comparator_behavioral.inc` next to the rendered
`.cir` files.

## Signal chain (aligned with Python / Verilog-A)

| Step | Effect | ngspice implementation |
| --- | --- | --- |
| 1 | Differential / single-ended input | `Bv_diff` B-source |
| 2 | Hysteresis | `Bv_diff_eff` feedback from `v_out_logic` |
| 3 | Input-referred noise | Python post-process at clock edges (seeded) |
| 4 | Clocked / latched decision | Python post-process when `MODE != 0` |
| 5 | Propagation delay | Python macromodel or RC output network |
| 6 | Kickback | Python post-process on decision edges |

**Impairments only** — no calibration overlays (`offset_trim_v`, `delay_trim_s`, etc.).

## Testbenches

| Netlist | Stimulus | Primary metrics |
| --- | --- | --- |
| `trip_sweep.cir` | Slow `vip` ramp vs fixed `vin = vref` | Trip voltage, offset error |
| `delay_step.cir` | `vip` step by `overdrive_v` after one clock | `t_pd` vs overdrive and `C_load` |

## Prerequisites

- [ngspice](https://ngspice.sourceforge.io/) 36+ (tested with ngspice 42)
- Python environment with this repo installed (`pip install -e .`)

## Quick start

```python
from pathlib import Path
from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig
from comparator_model.ngspice_engine import run_trip_sweep_testbench, run_delay_step_testbench

cfg = ComparatorConfig()
imp = ComparatorImpairmentConfig(offset_v=2e-3, c_load_f=200e-15)

trip = run_trip_sweep_testbench(output_dir=Path("outputs/ngspice"), cfg=cfg, imp=imp)
delay = run_delay_step_testbench(output_dir=Path("outputs/ngspice"), cfg=cfg, imp=imp)
```

Manual ngspice from the repository root:

```bash
cd testbench/ngspice
ngspice -b trip_sweep.cir
ngspice -b delay_step.cir
```

## Output layout

```text
outputs/ngspice/
  trip_waveform.csv
  delay_waveform.csv
  ngspice/
    trip_sweep.cir
    delay_step.cir
    comparator_behavioral.inc
    includes/
  logs/
    ngspice_trip_sweep.log
    ngspice_delay_step.log
    ngspice_trip_sweep.wrdata
    ngspice_delay_step.wrdata
```

## Tunable parameters

Rendered netlists override `.param` lines from `ComparatorConfig` and
`ComparatorImpairmentConfig`:

| Parameter | Config field | Role |
| --- | --- | --- |
| `MODE` | `mode` | 0=continuous, 1=clocked, 2=latched |
| `PORT_STYLE` | `port_style` | 0=differential, 1=single-ended |
| `OFFSET_V` | `offset_v` | Static input-referred offset |
| `HYSTERESIS_V` | `hysteresis_v` | Hysteresis width (V) |
| `THRESHOLD_OFFSET_V` | `threshold_offset_v` | Flash threshold impairment |
| `C_LOAD_F` | `c_load_f` | Output load capacitance |
| `T_PD_MIN`, `K_RC`, `K_OD` | delay macromodel | Propagation delay |
| `SIGMA_NOISE` | `sigma_noise_v` | Input-referred noise RMS |

Set all impairment fields to zero for ideal sign detection.
