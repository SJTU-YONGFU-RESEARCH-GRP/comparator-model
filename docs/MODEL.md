# Comparator Behavioral Model Reference

Deep modeling reference for **comparator-model**. For installation, CLI usage, and engine selection, see [README.md](README.md).

The Python package in `src/comparator_model/` is a numerical twin of `veriloga/configurable_comparator.va`. Post-simulation metrics are shared across engines.

---

## Overview

The model represents a **differential or single-ended comparator** at the behavioral level:

- **Input path:** static offset, per-index threshold offset (flash), hysteresis, input-referred noise
- **Decision:** sign of effective differential voltage (continuous or on `clk` rising edge)
- **Output path:** logic output with **load-dependent** delay through `R_out` and programmable `C_load`

| Mode | Behavior |
| --- | --- |
| **continuous** | Output tracks decision when `v_diff` crosses zero |
| **clocked** | Sample on `@(posedge clk)`; output after `t_pd` |
| **latched** | Clocked decision plus regeneration resolve time `t_resolve` |

| Port style | Effective differential |
| --- | --- |
| **single_ended** | `vip − vref − offset − threshold_offset` |
| **differential** | `vip − vin − offset − threshold_offset` |

| Use case | Threshold |
| --- | --- |
| **generic** / **sar** | `vref_v` |
| **flash** | `vref_v + (index − center) · lsb_v` plus `threshold_offsets_v[index]` |

### Testbenches

| Testbench | Stimulus | Metrics | Entry points |
| --- | --- | --- | --- |
| **Trip** | Slow `vip` sweep | `V_trip`, offset error | `simulate_trip_sweep()`, `run_trip.py` |
| **Hysteresis** | Up/down sweep | Hysteresis width | `simulate_hysteresis_sweep()`, `run_hysteresis.py` |
| **Delay** | Input step + overdrive | `t_pd`, vs `C_load` | `simulate_delay()`, `run_delay.py` |
| **Kickback** | Toggle near threshold | Δ`vip`, Δ`vin` | `simulate_kickback()`, `run_kickback.py` |

---

## Relationship to adc-model

| Concept | adc-model | comparator-model |
| --- | --- | --- |
| Quantization | `quantize_front_end()` | `comparator_decision()` |
| Per-code spread | `dnl_profile[k]` (V) | `threshold_offsets_v[k]` (V) |
| Offset | `offset_v` in AFE | `offset_v` impairment |
| Sample instant | `@(cross(clk))` | Same; explicit `t_pd` after decision |

**adc-model** remains the system model for full ADC INL/DNL/FFT. **comparator-model** is the reusable decision block for SAR slices, flash banks, or standalone characterization.

---

## Signal chain

```mermaid
flowchart LR
    subgraph input["Inputs"]
        VIP["vip"]
        VIN["vin / vref"]
        CLK["clk"]
    end

    subgraph afe["Front-end"]
        DIFF["v_diff eff"]
        HYST["hysteresis"]
        NOISE["noise"]
    end

    subgraph decide["Decision"]
        EDGE["clk edge or continuous"]
        DEC["sign"]
    end

    subgraph out["Output"]
        PD["t_pd = f overdrive, R_out, C_load"]
        VOUT["v_out"]
        KB["kickback"]
    end

    VIP --> DIFF
    VIN --> DIFF
    DIFF --> HYST --> NOISE --> EDGE --> DEC
    CLK --> EDGE
    DEC --> PD --> VOUT
    DEC --> KB
    VOUT -.->|"C_load"| PD
```

**Processing order:**

> offset / threshold → hysteresis → noise → decision → delay (`R_out`, `C_load`, overdrive) → output → kickback on edge

**Ideal path** (`ComparatorImpairmentConfig.enabled == False`): immediate decision, minimum `t_pd`.

---

## Equations

### Effective differential

Single-ended:

\[
v_{diff} = v_{ip} - v_{ref} - v_{offset} - \delta_{th}
\]

Differential:

\[
v_{diff} = v_{ip} - v_{in} - v_{offset} - \delta_{th}
\]

Flash index \(k\):

\[
v_{ref}(k) = v_{ref,0} + (k - k_{mid}) \cdot LSB
\qquad
\delta_{th} = \text{threshold\_offsets\_v}[k]
\]

\[
LSB = \frac{1}{2^{BITS}}
\]

### Hysteresis

\[
v_{diff,eff} = v_{diff} - d_{prev} \cdot \frac{W_{hyst}}{2}
\]

### Propagation delay and output load

\[
\tau_{out} = R_{out} \cdot C_{load}
\qquad
t_{pd} = t_{pd,min} + k_{rc}\,\tau_{out} + \frac{k_{od}}{\max(|v_{diff,eff}|,\, V_{od,min})}
\]

Programmable **`c_load_f`** slows the output edge — observable via `simulate_delay_vs_cload()`.

Latched mode:

\[
t_{resolve} = t_{resolve,0} + k_{meta}\,\tau_{out}\,\ln\frac{V_{meta}}{\max(|v_{diff,eff}|,\, V_{od,min})}
\]

### Kickback

\[
\Delta v_{ip} = -\frac{Q_{kb}}{C_{in,p}} \cdot \mathrm{sign}(\Delta decision)
\qquad
\Delta v_{in} = +\frac{Q_{kb}}{C_{in,n}} \cdot \mathrm{sign}(\Delta decision)
\]

---

## Configuration

### `ComparatorConfig`

| Field | Default | Description |
| --- | --- | --- |
| `mode` | `clocked` | `continuous`, `clocked`, `latched` |
| `port_style` | `single_ended` | `single_ended`, `differential` |
| `use_case` | `generic` | `generic`, `sar`, `flash` |
| `vref_v` | `0.5` | Reference (V) |
| `fs_hz` | `1e6` | Clock rate (Hz) |
| `bits` | `10` | Flash resolution |
| `flash_index` | `0` | Comparator index in flash bank |

### `ComparatorImpairmentConfig`

| Field | Default | Unit | Role |
| --- | --- | --- | --- |
| `offset_v` | `0` | V | Static offset |
| `hysteresis_v` | `0` | V | Hysteresis width |
| `sigma_noise_v` | `0` | V | Input noise RMS |
| `r_out_ohm` | `500` | Ω | Output resistance |
| `c_load_f` | `100e-15` | F | **Programmable output load** |
| `t_pd_min_s` | `50e-12` | s | Base delay |
| `threshold_offset_v` | `0` | V | Scalar threshold shift |
| `threshold_offsets_v` | — | V | Per-flash-index offsets |
| `kickback_coulombs` | `0` | C | Kickback charge |

---

## Multi-engine architecture

| Engine | Role |
| --- | --- |
| **Python** | Golden reference |
| **ngspice** | Behavioral netlist + hybrid clocked post-process |
| **Spectre** | Verilog-A `configurable_comparator.va` |

Parity checks (`compare_engine_metrics`):

| Metric | Typical tolerance |
| --- | --- |
| Trip offset error | ≤ 2 mV absolute when near zero |
| `t_pd` | ≤ 6% relative or 8 ps absolute |
| Hysteresis width | ≤ 1 mV absolute |

---

## Python API

```python
from comparator_model import (
    ComparatorConfig,
    ComparatorImpairmentConfig,
    ComparatorMode,
    PortStyle,
    UseCase,
    simulate_trip_sweep,
    simulate_delay,
    simulate_delay_vs_cload,
    compute_trip_metrics,
)

cfg = ComparatorConfig(
    mode=ComparatorMode.CLOCKED,
    port_style=PortStyle.DIFFERENTIAL,
    use_case=UseCase.SAR,
)
imp = ComparatorImpairmentConfig(offset_v=3e-3, c_load_f=2e-12)

trip = simulate_trip_sweep(cfg, imp)
delay = simulate_delay(cfg, imp, overdrive_v=20e-3)
```

---

## File index

| Path | Role |
| --- | --- |
| `src/comparator_model/config.py` | Dataclasses and enums |
| `src/comparator_model/model.py` | `comparator_step`, delay macromodel |
| `src/comparator_model/static.py` | Trip and hysteresis |
| `src/comparator_model/dynamic.py` | Delay and `C_load` sweep |
| `src/comparator_model/kickback.py` | Kickback bench |
| `src/comparator_model/ngspice_engine.py` | ngspice driver |
| `src/comparator_model/spectre_engine.py` | Spectre driver |
| `veriloga/configurable_comparator.va` | Reference Verilog-A |
