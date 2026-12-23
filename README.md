# comparator-model

[![License: CC BY 4.0](https://img.shields.io/badge/License-CC%20BY%204.0-green?logo=creativecommons&logoColor=white)](https://creativecommons.org/licenses/by/4.0/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-3776ab?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Version](https://img.shields.io/badge/version-0.3.0-blue?logo=semver&logoColor=white)](CHANGELOG.md)
[![Verilog-A](https://img.shields.io/badge/HDL-Verilog--A-00599C)](#veriloga-macromodel-configurable_comparatorva)
[![Simulators](https://img.shields.io/badge/simulators-Python%20%7C%20ngspice%20%7C%20Spectre-blueviolet)](#multi-engine-workflow)
[![Benches](https://img.shields.io/badge/benches-4-orange)](#scripts-and-cli)
[![Tests](https://img.shields.io/badge/tests-pytest%20(42%20passed)-0A9EDC?logo=pytest&logoColor=white)](#development)

**Configurable behavioral macromodels for continuous-time, clocked, and latched comparators** — single-ended and differential ports, generic / SAR / flash contexts — with one shared equation set across Python, ngspice, and Cadence Spectre.

From a single parameter set you can run `trip`, `hysteresis`, `delay` (including `t_pd` vs `C_load` and overdrive), and `kickback` benches; compare engines peer-to-peer; and ship a typed Python API, Verilog-A macromodel, and SPICE/Spectre testbenches. Equations and bench definitions are documented in [docs/MODEL.md](docs/MODEL.md) and [docs/bench_spec.md](docs/bench_spec.md).

- **Repository:** [SJTU-YONGFU-RESEARCH-GRP/comparator-model](https://github.com/SJTU-YONGFU-RESEARCH-GRP/comparator-model)
- **License:** CC BY 4.0 ([LICENSE](LICENSE))
- **Model reference:** [docs/MODEL.md](docs/MODEL.md)
- **Engines:** `python` (full macromodel), `ngspice` (`testbench/ngspice/*.cir`), `spectre` (`veriloga/configurable_comparator.va` + `testbench/spectre/*.scs`)

## Table of contents

- [Why this model?](#why-this-model)
- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Verilog-A macromodel (`configurable_comparator.va`)](#veriloga-macromodel-configurable_comparatorva)
- [Python API](#python-api)
- [Scripts and CLI](#scripts-and-cli)
- [Multi-engine workflow](#multi-engine-workflow)
- [Simulation results](#simulation-results)
- [Simulation plots (`python` vs `ngspice` vs `spectre` overlay)](#simulation-plots-python-vs-ngspice-vs-spectre-overlay)
- [Project layout](#project-layout)
- [Documentation](#documentation)
- [Development](#development)
- [References](#references)
- [License](#license)

## Why this model?

In **adc-model**, quantization collapses the analog front-end into a code; per-code threshold spread captures DNL but not the comparator as a reusable block. **`comparator-model`** extracts the decision element for realistic mixed-signal and system-level verification:

- **Mixed-signal & ADC front-end modeling:** Capture offset (`OFFSET_V`), positive-feedback hysteresis (`HYSTERESIS_V`), input-referred noise (`SIGMA_NOISE`), kickback charge injection (`KICKBACK_Q`), and input bias/offset currents (`IB_A`, `IOS_A`).
- **Timing & overdrive dispersion:** Model propagation delay vs overdrive (`K_OD / V_OD`), capacitive load (`R_OUT_OHM * C_LOAD_F`), asymmetric rising/falling delays (`T_PD_LH_MIN`, `T_PD_HL_MIN`), output edge times (`TR`, `TF`), and latched metastability resolution (`T_RESOLVE_0`, `K_META`, `V_META`).
- **Static rejection, droop & temperature:** Include `CMRR_DB`, `PSRR_V_PER_V`, output swing droop (`VOH_DROP_V`, `VOL_DROP_V`), optional input capacitance (`ENABLE_CIN`, `CIN_P`, `CIN_N`), live `$temperature` drift (`VOS_TC_V_PER_C`, `TPD_TC_PER_C`), and shutdown clamping (`SHDN_ACTIVE`).
- **Datasheet-to-Verilog-A continuity:** Calibrate directly against commercial comparators (e.g., TI `TLV3501`, `SBOS321E`) and verify parity in Cadence Spectre.

## Features

| Area | What is included |
| --- | --- |
| **Topologies** | Continuous (`MODE=0`), clocked (`MODE=1`), latched with metastability resolve term (`MODE=2`) |
| **Port styles** | Differential (`PORT_STYLE=0`, `vip − vin`) and single-ended (`PORT_STYLE=1`, `vip − VREF_V`) |
| **Use cases** | Generic, SAR slice, flash bank (`threshold_offsets_v` per index) |
| **Non-idealities** | `OFFSET_V`, positive-feedback `HYSTERESIS_V`, `CMRR_DB`, `PSRR_V_PER_V`, `IB_A`/`IOS_A`, `CIN_P`/`CIN_N` (`ENABLE_CIN`), `KICKBACK_Q`, `SIGMA_NOISE`, `VOH_DROP_V`/`VOL_DROP_V`, `R_OUT_OHM`/`C_LOAD_F`, asymmetric `T_PD_LH_MIN`/`T_PD_HL_MIN`, live `$temperature` drift, `SHDN_ACTIVE`, `IQ_A`/`IQSD_A`, `T_SHDN_ON_S`/`T_SHDN_OFF_S` |
| **Engines** | `python` (`src/comparator_model/`), `ngspice` (`testbench/ngspice/`), `spectre` (`veriloga/configurable_comparator.va` + `testbench/spectre/`) |
| **Benches** | `run_trip.py`, `run_hysteresis.py`, `run_delay.py`, `run_kickback.py` |
| **Artifacts** | Per-bench SVGs & CSVs, `comparator_metrics.json`, `REPORT.md`, `COMPARE_REPORT.md`, and 3-engine SVG overlays under `outputs/compare/` |

## Requirements

- **Python** 3.10+ (`numpy`, `matplotlib` — installed via `pyproject.toml`)
- **Optional:** [ngspice](https://ngspice.sourceforge.io/) 36+ on `PATH`
- **Optional:** Cadence Spectre with Verilog-A (AHDL) support on `PATH` (or `/eda/cadence/SPECTRE241/tools/bin/spectre`)

## Installation

```bash
cd comparator-model
./scripts/install_python.sh
source .venv/bin/activate
```

Or install manually:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Quick start

```bash
pytest -q
./scripts/run_all_simulations.sh --skip-missing --output-root outputs/parity_nonideal -- --offset-v 3e-3 --hysteresis-v 6e-3
python3 scripts/plot_overlay.py --input-root outputs/parity_nonideal --output-dir outputs/compare
```

Open `outputs/parity_nonideal/COMPARE_REPORT.md` for the cross-engine pass/fail table, or `outputs/parity_nonideal/<engine>/REPORT.md` for a single engine.

## Verilog-A macromodel (`configurable_comparator.va`)

[`veriloga/configurable_comparator.va`](veriloga/configurable_comparator.va) exposes ports `(vip, vin, clk, v_out)`:

- **Decision & hysteresis:** `v_diff_eff = v_diff + d_prev * HYSTERESIS_V / 2` (positive-feedback hysteresis, avoiding zero-crossing chatter in `MODE=0`).
- **Static offset terms:** `vos_eff = OFFSET_V + VOS_TC_V_PER_C * dt_c + vos_cmrr + vos_psrr` with `CMRR_DB`, `VCM_NOM_V`, `PSRR_V_PER_V`, and `VS_NOM_V`.
- **Propagation delay:** `t_pd = (t_pd_base + K_RC * R_OUT_OHM * C_LOAD_F + K_OD / max(|v_diff_eff|, V_OD_MIN)) * tpd_scale`, supporting asymmetric `T_PD_LH_MIN` / `T_PD_HL_MIN` in both continuous (`MODE=0`) and clocked/latched (`MODE=1`/`2`) modes.
- **Input currents & capacitance:** `IB_A`, `IOS_A`, kickback charge injection `ddt(q_kb)`, and optional `CIN_P`/`CIN_N` (`ENABLE_CIN`).
- **Output driver:** `transition(v_target, t_delay, TR, TF)` with `VOH_V - VOH_DROP_V`, `VOL_V + VOL_DROP_V`, and `SHDN_ACTIVE` clamp to `VOL_V`.
- **Documented & extended parameters:** `TPD_VS_PER_V` (supply-voltage delay scaling), `ENABLE_LIVE_OD` / `T_OD_PROBE_S` (causal live step-overdrive measurement in `MODE=0` without overriding `V_OD_MIN`), `ENABLE_INPUT_CLAMP` / `R_CLAMP_OHM` / `V_CLAMP_DROP_V` (input ESD diode clamp), `IQ_A`, `IQSD_A`, `T_SHDN_ON_S`, `T_SHDN_OFF_S`, plus Python helper `estimate_supply_current_a()`.

## Python API

```python
from comparator_model import (
    ComparatorConfig,
    ComparatorImpairmentConfig,
    PortStyle,
    UseCase,
    simulate_trip_sweep,
    simulate_hysteresis_sweep,
    simulate_delay,
    simulate_delay_vs_cload,
    compute_trip_metrics,
)

cfg = ComparatorConfig(port_style=PortStyle.SINGLE_ENDED, use_case=UseCase.GENERIC)
imp = ComparatorImpairmentConfig(
    offset_v=3e-3,
    hysteresis_v=6e-3,
    cmrr_db=70.0,
    psrr_v_per_v=100e-6,
    c_load_f=500e-15,
)

trip = simulate_trip_sweep(cfg, imp)
metrics = compute_trip_metrics(trip, cfg)
hyst = simulate_hysteresis_sweep(cfg, imp)
delay = simulate_delay(cfg, imp, overdrive_v=20e-3)
```

Public exports are listed in `comparator_model.__all__`.

## Scripts and CLI

| Script | Purpose |
| --- | --- |
| `scripts/install_python.sh` | Create `.venv` and editable install |
| `scripts/run_trip.py` | Static trip / offset sweep |
| `scripts/run_hysteresis.py` | Up/down hysteresis sweep |
| `scripts/run_delay.py` | Propagation delay & `--sweep-cload` |
| `scripts/run_kickback.py` | Kickback charge injection bench |
| `scripts/run_analysis.py` | Aggregate engine `REPORT.md` |
| `scripts/run_all_simulations.sh` | Batch all benches across engines |
| `scripts/compare_engines.py` | Cross-engine spread on `comparator_metrics.json` |
| `scripts/plot_overlay.py` | Generate 3-engine SVG overlays into `outputs/compare/` |

## Multi-engine workflow

```text
  docs/MODEL.md (equations)
        │
        ├── Python (src/comparator_model/)
        ├── ngspice (testbench/ngspice/*.cir)
        └── Spectre (veriloga/configurable_comparator.va + testbench/spectre/*.scs)
        │
        ▼
  scripts/run_*.py  →  outputs/<engine>/  →  COMPARE_REPORT.md & outputs/compare/*.svg
```

## Simulation results

Cross-engine parity snapshot (non-ideal run: `OFFSET_V = 3 mV`, `HYSTERESIS_V = 6 mV`, `outputs/parity_nonideal/COMPARE_REPORT.md` — **9/9 PASS**):

| Metric | Python | ngspice | Spectre | Spread | Limit | Status |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| `trip.v_trip_v` (V) | `0.505611` | `0.505611` | `0.505611` | `0.00%` | `2.0%` | yes |
| `trip.offset_error_v` (V) | `0.00561122` | `0.00561122` | `0.00561122` | `0.00%` | `2.0%` | yes |
| `delay.t_pd_model_s` (s) | `1.001e-07` | `1.001e-07` | `1.001e-07` | `0.00%` | `2.0%` | yes |
| `delay.t_pd_measured_s` (s) | `2.50977e-07` | `2.52858e-07` | `2.501e-07` | `0.75%` | `2.0%` | yes |
| `hysteresis.v_trip_up_v` (V) | `0.505611` | `0.505611` | `0.505611` | `0.00%` | `2.0%` | yes |
| `hysteresis.v_trip_dn_v` (V) | `0.5` | `0.5` | `0.5` | `0.00%` | `2.0%` | yes |
| `hysteresis.hysteresis_measured_v` (V) | `0.00561122` | `0.00561122` | `0.00561122` | `0.00%` | `2.0%` | yes |
| `kickback.delta_vip_v` (V) | `0` | `0` | `0` | `0` | `200 mV` | yes |
| `kickback.delta_vin_v` (V) | `0` | `0` | `0` | `0` | `200 mV` | yes |

> **All 3 engines (`python` / `ngspice` / `spectre`) now converge across all 9 metrics with zero `—` blanks** (`ngspice` `kickback_step.cir` uses smoothed `tanh` + RC feedback `R_hys`/`C_hys` for clean convergence when `HYSTERESIS_V > 0`).

> **Hardware Calibration:** Calibrated against TI **TLV3501** (`SBOS321E`, `MODE=0`) in `datasheet-lab/calibrations/tlv3501/` with **10/10** Cadence Spectre parity gates **PASS (`≤ 0.020%`)**: `tpd_20mv_lh/hl` (`0.011%`), `tpd_5mv_lh` (`0.005%`), `tpd_85c` (`0.012%`), `trip_vos` (`0.0%`), `hysteresis` (`0.020%`), `shdn_low` (`0.0%`), `cmrr_shift` (`0.0004%`), `psrr_shift` (`0.00003%`), and `voh_vol_droop` (`0.0%`).

## Simulation plots (`python` vs `ngspice` vs `spectre` overlay)

Generated by `python3 scripts/plot_overlay.py` into `outputs/compare/`.

#### Trip Sweep (Offset + Hysteresis)

![Comparator Trip Sweep](outputs/compare/trip_sweep.svg)

#### Delay Step Response

![Comparator Delay Step](outputs/compare/delay_step.svg)

#### Hysteresis Loop (Python / ngspice / Spectre)

![Comparator Hysteresis Loop](outputs/compare/hysteresis_sweep.svg)

#### Propagation Delay vs Capacitive Load

![Comparator Delay vs Cload](outputs/compare/delay_vs_cload.svg)

#### Kickback Transient (Non-Zero `KICKBACK_Q = 5 pC`)

![Comparator Kickback](outputs/compare/kickback.svg)

#### Propagation Delay vs. Overdrive (`TLV3501`)

![Comparator Delay vs Overdrive](outputs/compare/tpd_vs_overdrive.svg)

#### Propagation Delay vs. Temperature (`TLV3501`)

![Comparator Delay vs Temperature](outputs/compare/tpd_vs_temp.svg)

## Project layout

```text
comparator-model/
├── LICENSE
├── README.md
├── pyproject.toml
├── docs/
│   ├── MODEL.md               # Equations (authoritative)
│   └── bench_spec.md          # Bench definitions, engine matrix, parity
├── veriloga/
│   └── configurable_comparator.va
├── src/comparator_model/      # Python package
├── testbench/
│   ├── ngspice/               # SPICE netlists (.cir / .inc)
│   └── spectre/               # Spectre decks (.scs)
├── scripts/                   # Benches, batch runner, compare, plot_overlay
├── tests/                     # pytest suite (42 tests)
└── outputs/                   # Generated reports, SVGs, compare overlays, JSON metrics
```

## Documentation

| Document | Purpose |
| --- | --- |
| [docs/MODEL.md](docs/MODEL.md) | Equations, signal flow, configuration, benches, engines |
| [docs/bench_spec.md](docs/bench_spec.md) | Bench definitions, engine matrix, CLI, parity |
| [docs/README.md](docs/README.md) | Documentation index |
| [testbench/ngspice/README.md](testbench/ngspice/README.md) | ngspice netlist notes |
| [testbench/spectre/README.md](testbench/spectre/README.md) | Spectre deck notes |

## Development

```bash
source .venv/bin/activate
pytest -q
```

## References

- [adc-model](https://github.com/SJTU-YONGFU-RESEARCH-GRP/adc-model) — quantizer / per-code threshold spread
- [switch-model](https://github.com/SJTU-YONGFU-RESEARCH-GRP/switch-model) — charge injection vocabulary for kickback
- [dac-model](https://github.com/SJTU-YONGFU-RESEARCH-GRP/dac-model) — multi-engine project layout

## License

This work is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See [LICENSE](LICENSE) for the deed notice.

Copyright (c) 2026 SJTU-YONGFU-RESEARCH-GRP.
