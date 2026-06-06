# comparator-model

[![License: CC BY 4.0](https://img.shields.io/badge/License-CC%20BY%204.0-green?logo=creativecommons&logoColor=white)](https://creativecommons.org/licenses/by/4.0/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-3776ab.svg)](https://www.python.org/downloads/)
[![Version](https://img.shields.io/badge/version-0.1.0-blue?logo=semver&logoColor=white)](https://github.com/SJTU-YONGFU-RESEARCH-GRP/comparator-model)

Configurable **comparator** behavioral models in **Python** and **Verilog-A**, with testbenches for trip point, delay, hysteresis, kickback, and multi-engine regression. Layout follows sibling projects [adc-model](https://github.com/SJTU-YONGFU-RESEARCH-GRP/adc-model) and [dac-model](https://github.com/SJTU-YONGFU-RESEARCH-GRP/dac-model).

- **Repository:** [SJTU-YONGFU-RESEARCH-GRP/comparator-model](https://github.com/SJTU-YONGFU-RESEARCH-GRP/comparator-model)
- **License:** CC BY 4.0 (see [LICENSE](LICENSE))
- **Model reference:** [MODEL.md](MODEL.md)
- **Entry points:** `scripts/run_all_simulations.sh`, `scripts/run_trip.py`, `scripts/run_delay.py`, `scripts/compare_engines.py`

## Table of contents

- [Why this project](#why-this-project)
- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Python API](#python-api)
- [Simulation engines](#simulation-engines)
- [Project layout](#project-layout)
- [Documentation](#documentation)
- [References](#references)
- [License](#license)

## Why this project

In **adc-model**, quantization collapses the analog front-end into a code; per-code **comparator threshold spread** (`dnl_sigma_lsb`) models DNL but not the comparator as a reusable block. **comparator-model** extracts that decision element so you can:

- Characterize **offset**, **delay**, **hysteresis**, and **kickback** in isolation
- Observe how **input impairments** and **programmable output capacitive loading** (`c_load_f`) change trip point and propagation delay
- Reuse the block for **generic**, **SAR slice**, or **flash bank** contexts (single-ended and differential ports)

## Features

| Area | Support |
| --- | --- |
| **Topologies** | Continuous, clocked, latched (regenerative resolve term) |
| **Port styles** | Single-ended (`vip` vs `vref`), differential (`vip − vin`) |
| **Use cases** | Generic, SAR slice, flash array (`threshold_offsets_v` per index) |
| **Non-idealities** | Offset, hysteresis, input noise, kickback, `R_out` / programmable `C_load` |
| **Static metrics** | Trip voltage, offset error (mV / LSB), hysteresis width |
| **Dynamic metrics** | `t_pd` vs overdrive; `t_pd` vs `C_load` sweep |
| **Engines** | Python (primary), ngspice behavioral netlists, Spectre Verilog-A |

Variation arises from **impairment parameters** and **observable sweeps** — not from post-processing or calibration overlays.

## Requirements

- **Python** ≥ 3.10
- **numpy**, **matplotlib** (via `pyproject.toml`)
- **Optional:** [ngspice](https://ngspice.sourceforge.io/), Cadence Spectre with Verilog-A

## Installation

```bash
cd comparator-model
./scripts/install_python.sh
source .venv/bin/activate
```

## Quick start

```bash
# Trip / offset sweep
python scripts/run_trip.py --offset-v 3e-3 --output-dir outputs/python

# Delay vs programmable output load
python scripts/run_delay.py --c-load-f 500e-15 --sweep-cload --output-dir outputs/python

# Differential SAR-style port
python scripts/run_trip.py --port-style differential --use-case sar --output-dir outputs/python

# Flash comparator index with threshold offset
python scripts/run_trip.py --use-case flash --flash-index 512 --threshold-offset-v 1e-3

# Full multi-engine batch
./scripts/run_all_simulations.sh --skip-missing
python scripts/compare_engines.py --output-root outputs --check-parity
```

Combined report:

```bash
python scripts/run_analysis.py --output-dir outputs/python
```

## Python API

```python
from comparator_model import (
    ComparatorConfig,
    ComparatorImpairmentConfig,
    PortStyle,
    UseCase,
    simulate_trip_sweep,
    simulate_delay,
    simulate_delay_vs_cload,
    compute_trip_metrics,
)

cfg = ComparatorConfig(port_style=PortStyle.SINGLE_ENDED, use_case=UseCase.GENERIC)
imp = ComparatorImpairmentConfig(offset_v=3e-3, c_load_f=500e-15)

trip = simulate_trip_sweep(cfg, imp)
metrics = compute_trip_metrics(trip, cfg)
delay = simulate_delay(cfg, imp, overdrive_v=20e-3)
cload = simulate_delay_vs_cload(cfg, imp)
```

Public exports are listed in `comparator_model.__all__`.

## Simulation engines

| Engine | Role |
| --- | --- |
| **Python** | Golden reference; all benches |
| **ngspice** | Trip and delay netlists; hybrid post-process for clocked/noisy paths |
| **Spectre** | `veriloga/configurable_comparator.va` sign-off |

Hysteresis and kickback benches use the Python macromodel on all engines today; trip and delay invoke SPICE when `--simulator ngspice` or `--spectre`.

Cross-engine parity: `scripts/compare_engines.py --check-parity` after `run_all_simulations.sh`.

## Project layout

```text
comparator-model/
├── LICENSE
├── README.md
├── MODEL.md
├── docs/README.md
├── pyproject.toml
├── scripts/
│   ├── install_python.sh
│   ├── run_all_simulations.sh
│   ├── run_trip.py, run_hysteresis.py, run_delay.py, run_kickback.py
│   ├── run_analysis.py, compare_engines.py
├── src/comparator_model/
├── veriloga/configurable_comparator.va
├── testbench/ngspice/, testbench/spectre/
└── tests/
```

## Documentation

| Document | Purpose |
| --- | --- |
| [MODEL.md](MODEL.md) | Equations, signal flow, configuration, benches, engines |
| [docs/bench_spec.md](docs/bench_spec.md) | Bench definitions, engine matrix, CLI, parity |
| [docs/README.md](docs/README.md) | Documentation index |
| [testbench/ngspice/README.md](testbench/ngspice/README.md) | ngspice netlist notes |
| [testbench/spectre/README.md](testbench/spectre/README.md) | Spectre deck notes |

## References

- [adc-model](https://github.com/SJTU-YONGFU-RESEARCH-GRP/adc-model) — quantizer / per-code threshold spread
- [switch-model](https://github.com/SJTU-YONGFU-RESEARCH-GRP/switch-model) — charge injection vocabulary for kickback
- [dac-model](https://github.com/SJTU-YONGFU-RESEARCH-GRP/dac-model) — multi-engine project layout

## License

Licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). See [LICENSE](LICENSE).
