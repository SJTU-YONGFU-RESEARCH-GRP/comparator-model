"""Tests for propagation delay sweeps."""

from __future__ import annotations

import numpy as np

from comparator_model.config import ComparatorConfig, ComparatorImpairmentConfig
from comparator_model.dynamic import simulate_delay_vs_cload


def test_delay_sweep_vs_cload_monotonic() -> None:
    """Propagation delay increases monotonically with C_load."""
    cfg = ComparatorConfig()
    imp = ComparatorImpairmentConfig()
    loads = [50e-15, 100e-15, 500e-15, 2e-12]
    table = simulate_delay_vs_cload(cfg, imp, loads, overdrive_v=10e-3)
    t_pd = np.array([row.t_pd_model_s for row in table.rows], dtype=np.float64)
    assert np.all(np.diff(t_pd) >= 0.0)
    assert t_pd[-1] > t_pd[0]
