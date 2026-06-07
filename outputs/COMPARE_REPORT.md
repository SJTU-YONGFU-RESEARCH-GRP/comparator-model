# Comparator engine comparison

```text
Engine comparison vs python (python / ngspice / spectre)

Metric                           Mode            Limit       Spread   OK
------------------------------------------------------------------------
trip.offset_error_v              absolute    20.000 µV            0  yes
    python (ref): 0
    ngspice: 0
    spectre: 0
delay.t_pd_model_s               relative         2.0%        0.00%  yes
    python (ref): 1.001e-07
    ngspice: 1.001e-07
    spectre: 1.001e-07
hysteresis.hysteresis_measured_v absolute    20.000 µV      1.6e-10  yes
    python (ref): 0
    ngspice: 0
    spectre: 1.60321e-10
kickback.delta_vip_v             absolute 200000.00 ps            0  yes
    python (ref): 0
    ngspice: 0
    spectre: 0

PASS
```
