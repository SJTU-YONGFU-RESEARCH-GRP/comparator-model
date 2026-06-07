# Testbench specification

Self-contained bench definitions for **comparator-model**. Metric names and default sweeps follow the behavioral macromodel in [MODEL.md](../MODEL.md); no external schematic is required to run this package.

## Multi-engine rule

Each engine (**python**, **ngspice**, **spectre**) must run its **own** implementation of the macromodel in [MODEL.md](../MODEL.md). No engine is “golden”; reported metrics must come from that engine’s simulation and extractor. `compare_engines.py` reports cross-engine spread (with parity **n/a** for python-only benches) and optional `--check-parity` exit status.

Spectre hysteresis and kickback use native Verilog-A ``v_out``. ngspice kickback uses native behavioral charge injection (``Bkick_p``/``Bkick_n`` through soft input ``vip_stim``/``RIN_KB``). ngspice hysteresis exports native ``v_diff`` and replays decisions in Python (ngspice B-sources cannot match VA ``@(cross)`` on long ramps). Trip and delay use native simulation when continuous with no noise, hysteresis, or kickback; otherwise ngspice and Spectre apply hybrid Python post-processing for clocked paths and VA-aligned input-referred noise. See [testbench/ngspice/README.md](../testbench/ngspice/README.md).

## Default sweep configuration

Configured via ``BenchSweepConfig`` (``--vip-span-v``, ``--num-points``, ``--overdrive-v``, ``--num-periods``):

| Parameter | Default | CLI override |
| --- | --- | --- |
| Trip / hysteresis half-span | 0.2 V | `--vip-span-v` |
| Sweep points | 500 | `--num-points` |
| Delay step overdrive | 10 mV | `--overdrive-v` |
| Clock periods (delay bench) | 5 | `--num-periods` |
| C_load sweep (optional) | 50, 100, 200, 500 fF, 1 pF | `--c-load-values` |

Spectre and ngspice netlists receive sweep parameters from ``ComparatorConfig`` / ``ComparatorImpairmentConfig`` at render time.

## Engine support matrix

| Bench | Script | python | ngspice | spectre |
| --- | --- | --- | --- | --- |
| Trip / offset | `run_trip.py` | Full | ``trip_sweep.cir`` + hybrid post-process when noisy/clocked | Verilog-A ``trip_sweep.scs`` |
| Hysteresis | `run_hysteresis.py` | Full | ``hysteresis_sweep.cir`` (native ``v_diff`` + Python replay) | Verilog-A ``hysteresis_sweep.scs`` (native ``v_out``) |
| Delay | `run_delay.py` | Full | ``delay_step.cir`` + hybrid post-process when noisy/clocked | Verilog-A ``delay_step.scs`` |
| Kickback | `run_kickback.py` | Full | ``kickback_step.cir`` (behavioral + B-source charge, ``vip_stim``/``RIN_KB``) | Verilog-A ``kickback_step.scs`` |

Batch runner ``scripts/run_all_simulations.sh`` invokes all four benches for each available engine (when binaries exist) and writes ``COMPARE_REPORT.md``.

## Benches

### Trip (`run_trip.py`)

| Output | Definition | Unit |
| --- | --- | --- |
| `v_trip_v` | Input voltage where output toggles | V |
| `v_ref_expected_v` | Expected reference (flash-aware) | V |
| `offset_error_v` | ``v_trip - v_ref_expected`` | V |
| `offset_error_lsb` | Offset in LSB (flash use case) | LSB |

**Artifacts:** ``trip_waveform.csv``, ``trip_sweep.svg``, ``trip_metrics.json``; merged into ``comparator_metrics.json`` → ``trip``.

**Netlists:** ``testbench/ngspice/trip_sweep.cir``, ``testbench/spectre/trip_sweep.scs``.

### Hysteresis (`run_hysteresis.py`)

| Output | Definition | Unit |
| --- | --- | --- |
| `v_trip_up_v` | Rising-sweep trip voltage | V |
| `v_trip_dn_v` | Falling-sweep trip voltage | V |
| `hysteresis_measured_v` | ``|v_trip_up - v_trip_dn|`` | V |
| `hysteresis_config_v` | Configured ``hysteresis_v`` | V |

**Artifacts:** ``hysteresis_sweep.svg``, ``hysteresis_metrics.json``; merged into ``comparator_metrics.json`` → ``hysteresis``.

**Netlists:** ``testbench/ngspice/hysteresis_sweep.cir``, ``testbench/spectre/hysteresis_sweep.scs``. ngspice and Spectre sample native ``v_out`` on clock edges aligned to the N-point stepwise PWL grid (no Python finalize). Both engines force clocked mode, hold each ``vip`` sample constant over one clock period, and zero ``t_pd_min``, ``k_rc``, and ``k_od`` so ``v_out`` toggles at the sample instant, matching ``simulate_hysteresis_sweep``.

### Delay (`run_delay.py`)

| Output | Definition | Unit |
| --- | --- | --- |
| `t_pd_measured_s` | Measured propagation delay (clock edge → output cross) | s |
| `t_pd_model_s` | Macromodel prediction | s |
| `overdrive_v` | Input step overdrive | V |
| `c_load_f` | Output load capacitance | F |
| `c_load_sweep` | Optional ``t_pd`` vs ``C_load`` table | — |

**Artifacts:** ``delay_waveform.csv``, ``delay_bench.svg``, ``delay_vs_cload.svg`` (with ``--sweep-cload``), ``delay_metrics.json``; merged into ``comparator_metrics.json`` → ``delay``.

**Netlists:** ``testbench/ngspice/delay_step.cir``, ``testbench/spectre/delay_step.scs``.

### Kickback (`run_kickback.py`)

| Output | Definition | Unit |
| --- | --- | --- |
| `delta_vip_v` | Kickback impulse on ``vip`` | V |
| `delta_vin_v` | Kickback impulse on ``vin`` | V |
| `v_diff_before_v` | Effective differential before toggle | V |
| `kickback_coulombs` | Configured charge per edge | C |

Disabled when ``--ideal`` or ``kickback_coulombs`` is zero.

**Artifacts:** ``kickback_metrics.json``; merged into ``comparator_metrics.json`` → ``kickback``.

**Netlists:** ``testbench/ngspice/kickback_step.cir``, ``testbench/spectre/kickback_step.scs``. Both engines run continuous mode with soft input: ``vip_stim`` drives ``vip`` through ``RIN_KB`` (1 MΩ). Spectre injects kickback charge in Verilog-A (``I(vip) <+ ddt(q_kb_p)``); ngspice uses ``Bkick_p``/``Bkick_n`` B-source currents on output edges (``KICKBACK_Q``/``CIN_P``/``CIN_N``). Metrics come from exported ``vip``/``vin`` waveforms (no Python finalize).

## Unified outputs

Each engine directory ``outputs/<engine>/`` accumulates:

| File | Content |
| --- | --- |
| `comparator_metrics.json` | Scalar metrics by section (merged across benches) |
| `trip_metrics.json`, `hysteresis_metrics.json`, … | Per-bench JSON snapshots |
| `REPORT.md` | Index of bench figures and metric table |
| `logs/` | Simulation logs, rendered netlists, Verilog-A copies |

Cross-engine summary: ``outputs/COMPARE_REPORT.md``.

## Port naming

Abstract ports used in Python and Verilog-A:

| Port | Role |
| --- | --- |
| `vip` | Positive input |
| `vin` / `vref` | Negative input or reference (single-ended) |
| `clk` | Clock (clocked / latched modes) |
| `v_out` | Logic output |
| `vdd`, `vss` | Supplies |

## CLI flags

### Shared (all bench scripts)

| Flag | Default | Description |
| --- | --- | --- |
| `--simulator` | `python` | `python`, `ngspice`, or `spectre` |
| `--output-dir` | `outputs/python` | CSV, SVG, metrics destination |
| `--mode` | `clocked` | `continuous`, `clocked`, `latched` |
| `--port-style` | `single_ended` | `single_ended`, `differential` |
| `--use-case` | `generic` | `generic`, `sar`, `flash` |
| `--vref-v` | `0.5` | Reference voltage (V) |
| `--fs` | `1e6` | Clock rate (Hz) |
| `--bits` | `10` | Flash resolution |
| `--flash-index` | `0` | Flash comparator index |
| `--ideal` | off | Disable all impairments |
| `--offset-v` | `0` | Input offset (V) |
| `--hysteresis-v` | `0` | Hysteresis width (V) |
| `--c-load-f` | `100e-15` | Output load (F) |
| `--kickback-coulombs` | `0` | Kickback charge (C) |
| `--vip-span-v` | `0.2` | Trip/hysteresis sweep half-span (V) |
| `--num-points` | `500` | Sweep sample count |
| `--overdrive-v` | `10e-3` | Delay step overdrive (V) |
| `--num-periods` | `5` | Clock periods in delay bench |

### Per-bench extras

| Script | Flag | Description |
| --- | --- | --- |
| `run_delay.py` | `--sweep-cload` | Also sweep ``C_load`` and write ``delay_vs_cload.svg`` |
| `run_delay.py` | `--c-load-values` | Custom ``C_load`` list (F) |
| `run_kickback.py` | `--vip-near-trip-v` | Input slightly above trip (V); auto when omitted |

### Batch and comparison

| Script | Flag | Description |
| --- | --- | --- |
| `run_all_simulations.sh` | `--output-root DIR` | Base output directory (default: ``outputs``) |
| `run_all_simulations.sh` | `--skip-missing` | Skip ngspice/spectre when binaries absent |
| `run_all_simulations.sh` | `--ideal` | Pass ``--ideal`` to each bench |
| `run_all_simulations.sh` | `--sweep-cload` | Pass ``--sweep-cload`` to ``run_delay.py`` |
| `compare_engines.py` | `--output-root DIR` | Root with per-engine subfolders |
| `compare_engines.py` | `--check-parity` | Exit non-zero when spread exceeds tolerance |
| `compare_engines.py` | `--engines` | Subset of ``python ngspice spectre`` |

## Parity tolerances

``compare_engine_metrics`` in ``src/comparator_model/compare.py`` compares metrics vs the **Python reference** using dac-model-style rules (default **2%** relative tolerance). When the reference magnitude is below a near-zero threshold, an absolute tolerance applies instead.

| Metric key | Relative tol | Absolute tol | Notes |
| --- | --- | --- | --- |
| `trip.offset_error_v` | 2% | 20 µV | Absolute used when \|value\| < 20 µV |
| `delay.t_pd_model_s` | 2% | 2 ps | Macromodel formula; absolute when \|value\| < 2 ps |
| `hysteresis.hysteresis_measured_v` | 2% | 20 µV | Absolute used when \|value\| < 20 µV |
| `kickback.delta_vip_v` | 2% | 200 nV | Absolute used when \|value\| < 200 nV |

Trip benches on ngspice/Spectre replay decisions with ``CapturePolicy.STATIC_RAMP`` when hybrid finalize is active (clocked mode or ``sigma_noise_v > 0``), matching the Python ``simulate_trip_sweep`` grid. Hysteresis and kickback always use native ``v_out``. Trip/delay benches without clocked mode or noise use native behavioral ``v_out``. Delay parity uses ``t_pd_model_s`` from ``propagation_delay_s()``, not grid-measured ``t_pd_measured_s``.

When fewer than two engines produced a metric, that row is skipped. Hysteresis and kickback parity is trivial when default impairments are zero (all engines report 0).

## Example commands

```bash
# Trip with offset
python scripts/run_trip.py --offset-v 3e-3 --output-dir outputs/python

# Delay with programmable load sweep
python scripts/run_delay.py --c-load-f 500e-15 --sweep-cload --output-dir outputs/python

# Hysteresis characterization
python scripts/run_hysteresis.py --hysteresis-v 5e-3 --output-dir outputs/python

# Kickback near threshold
python scripts/run_kickback.py --kickback-coulombs 10e-15 --output-dir outputs/python

# Differential SAR-style ports
python scripts/run_trip.py --port-style differential --use-case sar --output-dir outputs/python

# Flash comparator with threshold offset
python scripts/run_trip.py --use-case flash --flash-index 512 --threshold-offset-v 1e-3

# ngspice trip bench
python scripts/run_trip.py --simulator ngspice --offset-v 2e-3 --output-dir outputs/ngspice

# Spectre delay bench
python scripts/run_delay.py --spectre --c-load-f 200e-15 --output-dir outputs/spectre

# Full multi-engine batch
./scripts/run_all_simulations.sh --skip-missing

# Cross-engine parity check
python scripts/compare_engines.py --output-root outputs --check-parity
```
