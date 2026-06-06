# Spectre testbenches

Verilog-A simulations for `configurable_comparator` using Cadence Spectre.

## Prerequisites

- Cadence Spectre with Verilog-A (AHDL) support
- Python environment with this repo installed (`pip install -e .`)

## Recommended: Python driver

Use `spectre_engine.py` so netlists are rendered with your configuration, waveforms are
exported to CSV, and Spectre debris stays under the output tree:

```python
from pathlib import Path
from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig
from comparator_model.spectre_engine import run_trip_sweep_testbench, run_delay_step_testbench

cfg = ComparatorConfig()
imp = ComparatorImpairmentConfig(offset_v=2e-3, c_load_f=200e-15)

trip = run_trip_sweep_testbench(output_dir=Path("outputs/spectre"), cfg=cfg, imp=imp)
delay = run_delay_step_testbench(output_dir=Path("outputs/spectre"), cfg=cfg, imp=imp)
```

### Spectre run directory (Python driver)

The driver runs Spectre in `<output-dir>/logs/` (not the repository root):

| Artifact | Location | Purpose |
| --- | --- | --- |
| `*.nutascii` | `<output-dir>/logs/<test>.nutascii` | Transient waveform export |
| `<test>.ahdlSimDB/` | `<output-dir>/logs/` | Verilog-A compile cache |
| `netlists/<test>.scs` | `<output-dir>/logs/netlists/` | Rendered netlist (absolute `ahdl_include`) |
| `spectre_*.log` | `<output-dir>/logs/` | Captured simulator stdout |

Legacy `status` and `*.ahdlSimDB/` in the **repo root** from manual CLI runs are removed
automatically when you use the Python driver.

## Manual CLI (optional)

```bash
spectre testbench/spectre/trip_sweep.scs -format nutascii -raw ./trip.raw
spectre testbench/spectre/delay_step.scs -format nutascii -raw ./delay.raw
```

Prefer the Python driver to keep the repo root clean and to override parameters from
`ComparatorConfig` / `ComparatorImpairmentConfig`.

## Testbenches

| Netlist | Stimulus | Primary metrics |
| --- | --- | --- |
| `trip_sweep.scs` | Slow `vip` ramp vs fixed `vin = vref` | Trip voltage, offset error |
| `delay_step.scs` | `vip` step by `overdrive_v` after one clock | `t_pd` vs overdrive and `C_load` |

## Clock and sampling

Spectre testbenches use a `1/fs` clock (`period=1/fs`, 50 % duty). Clocked and latched
modes sample on `@(cross(clk, +1))` inside `veriloga/configurable_comparator.va`.

## Tunable parameters

Rendered netlists override the `parameters` block from the templates:

| Parameter | Config field | Role |
| --- | --- | --- |
| `mode` | `mode` | 0=continuous, 1=clocked, 2=latched |
| `port_style` | `port_style` | 0=differential, 1=single-ended |
| `offset_v` | `offset_v` | Static input-referred offset |
| `hysteresis_v` | `hysteresis_v` | Hysteresis width (V) |
| `threshold_offset_v` | `threshold_offset_v` | Flash threshold impairment |
| `c_load_f` | `c_load_f` | Output load capacitance |
| `sigma_noise` | `sigma_noise_v` | Input-referred noise RMS |
| `kickback_q` | `kickback_coulombs` | Kickback charge per edge |

**No calibration parameters** — variation is through impairments only.

## Output layout

```text
outputs/spectre/
  trip_waveform.csv
  delay_waveform.csv
  logs/
    spectre_trip_sweep.log
    spectre_delay_step.log
    trip_sweep.nutascii
    delay_step.nutascii
    trip_sweep.ahdlSimDB/
    netlists/
      trip_sweep.scs
      delay_step.scs
      configurable_comparator.va
```

## Python-only fallback

If Spectre is unavailable, use the Python or ngspice engines with the same configuration
objects. See [testbench/ngspice/README.md](../ngspice/README.md).
