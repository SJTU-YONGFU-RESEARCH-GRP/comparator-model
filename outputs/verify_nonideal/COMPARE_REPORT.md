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
    python (ref): 5.01e-08
    ngspice: 5.01e-08
    spectre: 5.01e-08
hysteresis.hysteresis_measured_v relative         2.0%        0.00%  yes
    python (ref): 0.00721443
    ngspice: 0.00721443
    spectre: 0.00721443
kickback.delta_vip_v             relative         2.0%        0.00%  yes
    python (ref): -0.1
    ngspice: -0.1
    spectre: -0.1

PASS
```
