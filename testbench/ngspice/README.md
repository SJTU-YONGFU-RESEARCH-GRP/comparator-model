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
| 2 | Hysteresis | `Bv_diff_eff` feedback from `v_out_logic` (native in hysteresis/kickback benches) |
| 3 | Input-referred noise | Python post-process at clock edges on **trip/delay** when `SIGMA_NOISE > 0` (B-sources cannot replicate VA `$random`) |
| 4 | Clocked / latched decision | Native behavioral in hysteresis bench; Python post-process on trip/delay when `MODE != 0` |
| 5 | Propagation delay | Native RC output network (`Rout`, `Cload`); hysteresis zeros `T_PD_MIN`/`K_RC`/`K_OD` |
| 6 | Kickback | `Bkick_p` / `Bkick_n` B-source currents on output edges (native in kickback bench) |

**Impairments only** — no calibration overlays (`offset_trim_v`, `delay_trim_s`, etc.).

## Testbenches

| Netlist | Stimulus | Primary metrics |
| --- | --- | --- |
| `trip_sweep.cir` | Slow `vip` ramp vs fixed `vin = vref` | Trip voltage, offset error |
| `hysteresis_sweep.cir` | Stepwise up/down `vip` ramp, clocked sampling | Hysteresis width (`v_trip_up`, `v_trip_dn`) |
| `delay_step.cir` | `vip` step by `overdrive_v` after one clock | `t_pd` vs overdrive and `C_load` |
| `kickback_step.cir` | `vip_stim` step through `RIN_KB`, toggle near trip | Δ`vip`, Δ`vin` |

## Prerequisites

- [ngspice](https://ngspice.sourceforge.io/) 36+ (tested with ngspice 42)
- Python environment with this repo installed (`pip install -e .`)

## Quick start

```python
from pathlib import Path
from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig
from comparator_model.ngspice_engine import (
    run_delay_step_testbench,
    run_hysteresis_sweep_testbench,
    run_kickback_step_testbench,
    run_trip_sweep_testbench,
)

cfg = ComparatorConfig()
imp = ComparatorImpairmentConfig(offset_v=2e-3, c_load_f=200e-15)

trip = run_trip_sweep_testbench(output_dir=Path("outputs/ngspice"), cfg=cfg, imp=imp)
hyst = run_hysteresis_sweep_testbench(
    output_dir=Path("outputs/ngspice"),
    cfg=cfg,
    imp=ComparatorImpairmentConfig(hysteresis_v=5e-3),
)
delay = run_delay_step_testbench(output_dir=Path("outputs/ngspice"), cfg=cfg, imp=imp)
kick = run_kickback_step_testbench(
    output_dir=Path("outputs/ngspice"),
    cfg=cfg,
    imp=ComparatorImpairmentConfig(kickback_coulombs=10e-15),
)
```

Manual ngspice from the repository root:

```bash
cd testbench/ngspice
ngspice -b trip_sweep.cir
ngspice -b hysteresis_sweep.cir
ngspice -b delay_step.cir
ngspice -b kickback_step.cir
```

Rendered netlists for hysteresis and kickback are written under `outputs/<engine>/ngspice/` at run time (no static templates in this directory).

## Output layout

```text
outputs/ngspice/
  trip_waveform.csv
  hysteresis_waveform.csv
  delay_waveform.csv
  kickback_waveform.csv
  ngspice/
    trip_sweep.cir
    hysteresis_sweep.cir
    delay_step.cir
    kickback_step.cir
    comparator_behavioral.inc
    includes/
  logs/
    ngspice_trip_sweep.log
    ngspice_hysteresis_sweep.log
    ngspice_delay_step.log
    ngspice_kickback_step.log
    ngspice_trip_sweep.wrdata
    ngspice_hysteresis_sweep.wrdata
    ngspice_delay_step.wrdata
    ngspice_kickback_step.wrdata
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
| `SIGMA_NOISE` | `sigma_noise_v` | Input-referred noise RMS (trip/delay finalize in Python when > 0) |
| `KICKBACK_Q` | `kickback_coulombs` | Kickback charge per output edge (kickback bench) |
| `CIN_P`, `CIN_N` | `cin_p_f`, `cin_n_f` | Input capacitance for charge-to-voltage conversion |
| `RIN_KB` | fixed 1 MΩ | Series resistor from `vip_stim` to `vip` (kickback bench) |

Set all impairment fields to zero for ideal sign detection.

## Hybrid Python finalize (trip / delay only)

When `MODE != 0`, `sigma_noise_v > 0`, `hysteresis_v > 0`, or `kickback_coulombs != 0`, trip and delay netlists export `v_diff` and `ngspice_engine.py` replays comparator decisions in Python (seeded noise, clock edges). Hysteresis and kickback benches always export native `v_out` and skip finalize. Noise on trip/delay cannot be modeled in B-sources because ngspice lacks Verilog-A `$random`.
