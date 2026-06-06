# comparator-model — bench summary

- **Generated:** 2026-06-06 17:18:04 UTC
- **Engine:** spectre

## Metrics

| Key | Value |
| --- | --- |
| `delay.c_load_f` | 1e-13 |
| `delay.engine` | spectre |
| `delay.overdrive_v` | 0.01 |
| `delay.port_style` | single_ended |
| `delay.t_pd_measured_s` | 1.001e-07 |
| `delay.t_pd_model_s` | 1.001e-07 |
| `delay.use_case` | generic |
| `hysteresis.engine` | spectre |
| `hysteresis.hysteresis_config_v` | 0 |
| `hysteresis.hysteresis_measured_v` | 0 |
| `hysteresis.port_style` | single_ended |
| `hysteresis.use_case` | generic |
| `hysteresis.v_trip_dn_v` | 0.5 |
| `hysteresis.v_trip_up_v` | 0.5 |
| `kickback.decision` | -1 |
| `kickback.delta_vin_v` | 0 |
| `kickback.delta_vip_v` | 0 |
| `kickback.engine` | spectre |
| `kickback.kickback_coulombs` | 0 |
| `kickback.port_style` | single_ended |
| `kickback.prev_decision` | 1 |
| `kickback.use_case` | generic |
| `kickback.v_diff_before_v` | -1e-06 |
| `trip.engine` | spectre |
| `trip.offset_error_lsb` | 1.813 |
| `trip.offset_error_v` | 0.001771 |
| `trip.port_style` | single_ended |
| `trip.use_case` | generic |
| `trip.v_ref_expected_v` | 0.5 |
| `trip.v_trip_v` | 0.5018 |

## Figures

![Trip / offset sweep](trip_sweep.svg)

*Trip / offset sweep*

![Hysteresis sweep](hysteresis_sweep.svg)

*Hysteresis sweep*

![Propagation delay](delay_bench.svg)

*Propagation delay*
