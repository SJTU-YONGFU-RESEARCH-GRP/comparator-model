# Comparator engine comparison

```text
Engine comparison (python / ngspice / spectre)

Metric                             Spread %    Tol %   OK
------------------------------------------------------------
trip.offset_error_v                   92.07    100.0  yes
    python: 0
    ngspice: 0.00184142
    spectre: 0.00177052
delay.t_pd_measured_s                  8.48     10.0  yes
    python: 1.09375e-07
    ngspice: 1.02928e-07
    spectre: 1.001e-07
hysteresis.hysteresis_measured_v       0.00    100.0  yes
    python: 0
    ngspice: 0
    spectre: 0
kickback.delta_vip_v                   0.00    100.0  yes
    python: 0
    ngspice: 0
    spectre: 0

PASS
```
