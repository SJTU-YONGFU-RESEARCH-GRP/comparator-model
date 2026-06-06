"""Input-referred noise sampling for comparator decisions."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from comparator_model.config import ComparatorImpairmentConfig


def sample_input_noise(
    imp: ComparatorImpairmentConfig,
    rng: np.random.Generator,
) -> float:
    """Draw one input-referred noise sample (V).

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
    """Draw an array of input-referred noise samples (V)."""
    if num_samples < 0:
        msg = f"num_samples must be non-negative, got {num_samples}"
        raise ValueError(msg)
    generator = rng if rng is not None else np.random.default_rng(imp.noise_seed)
    if imp.sigma_noise_v <= 0.0:
        return np.zeros(num_samples, dtype=np.float64)
    return generator.normal(scale=imp.sigma_noise_v, size=num_samples).astype(np.float64)
