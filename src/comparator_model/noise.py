"""Input-referred noise sampling for comparator decisions."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from comparator_model.config import ComparatorImpairmentConfig

# Cadence Spectre / Verilog-A ``$random(seed)`` uses a 32-bit LCG. Constants were
# matched by probing AHDL ``$random`` against native ``configurable_comparator.va``
# trip noise (seed=42, sigma_noise=2 mV).
_VA_RANDOM_A = 69074
_VA_RANDOM_C = 9
_VA_NOISE_UNIFORMS = 12


def va_random(seed: int) -> int:
    """Return one Spectre-compatible ``$random(seed)`` draw.

    Args:
        seed: 32-bit integer seed passed to Verilog-A ``$random``.

    Returns:
        Signed 32-bit pseudo-random integer matching Spectre AHDL ``$random``.
    """
    value = (_VA_RANDOM_A * (seed & 0xFFFFFFFF) + _VA_RANDOM_C) & 0xFFFFFFFF
    if value >= 0x80000000:
        return value - 0x100000000
    return value


def sample_va_noise(
    imp: ComparatorImpairmentConfig,
    edge_count: int,
) -> float:
    """Draw input-referred noise using the Verilog-A Irwin-Hall model (V).

    Matches ``configurable_comparator.va``:

    .. code-block:: verilog

        sum_u = 0;
        for (ki = 0; ki < 12; ki = ki + 1) begin
            rand_seed = NOISE_SEED + edge_count * 13 + ki;
            sum_u = sum_u + (($random(rand_seed) & 65535) / 65535.0);
        end
        n_noise = SIGMA_NOISE * (sum_u - 6.0);

    Args:
        imp: Impairment configuration with ``sigma_noise_v`` and ``noise_seed``.
        edge_count: Decision-edge index (incremented after each decided sample).

    Returns:
        Input-referred noise voltage (V); 0 when ``sigma_noise_v`` is zero.
    """
    if imp.sigma_noise_v <= 0.0:
        return 0.0

    sum_u = 0.0
    for ki in range(_VA_NOISE_UNIFORMS):
        rand_seed = imp.noise_seed + edge_count * 13 + ki
        sum_u += (va_random(rand_seed) & 65535) / 65535.0
    return imp.sigma_noise_v * (sum_u - float(_VA_NOISE_UNIFORMS / 2))


def sample_input_noise(
    imp: ComparatorImpairmentConfig,
    rng: np.random.Generator,
) -> float:
    """Draw one Gaussian input-referred noise sample (V).

    Legacy helper for statistical benches; comparator replay uses
    :func:`sample_va_noise` to match Verilog-A.

    Args:
        imp: Impairment configuration with ``sigma_noise_v`` RMS.
        rng: NumPy random generator.

    Returns:
        Zero-mean Gaussian noise voltage (V); 0 when ``sigma_noise_v`` is zero.
    """
    if imp.sigma_noise_v <= 0.0:
        return 0.0
    return float(rng.normal(scale=imp.sigma_noise_v))


def sample_input_noise_array(
    imp: ComparatorImpairmentConfig,
    num_samples: int,
    rng: np.random.Generator | None = None,
) -> NDArray[np.float64]:
    """Draw an array of Gaussian input-referred noise samples (V)."""
    if num_samples < 0:
        msg = f"num_samples must be non-negative, got {num_samples}"
        raise ValueError(msg)
    generator = rng if rng is not None else np.random.default_rng(imp.noise_seed)
    if imp.sigma_noise_v <= 0.0:
        return np.zeros(num_samples, dtype=np.float64)
    return generator.normal(scale=imp.sigma_noise_v, size=num_samples).astype(np.float64)
