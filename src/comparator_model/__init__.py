"""comparator-model: configurable comparator behavioral models."""

from comparator_model.compare import (
    CompareResult,
    compare_engine_metrics,
    format_compare_table,
)
from comparator_model.config import (
    BenchSweepConfig,
    CapturePolicy,
    ComparatorConfig,
    ComparatorImpairmentConfig,
    ComparatorMode,
    PortStyle,
    UseCase,
)
from comparator_model.dynamic import (
    CloadDelayRow,
    CloadDelayTable,
    DelayWaveform,
    plot_delay,
    plot_delay_vs_cload,
    simulate_delay,
    simulate_delay_vs_cload,
)
from comparator_model.kickback import KickbackResult, kickback_from_waveform, simulate_kickback
from comparator_model.model import (
    ComparatorState,
    ComparatorStepResult,
    apply_hysteresis,
    comparator_decision,
    comparator_step,
    compute_propagation_delay,
    decision_to_v_out,
    effective_differential,
    flash_decision,
    kickback_deltas,
    propagation_delay_s,
    resolve_time_s,
)
from comparator_model.noise import (
    sample_input_noise,
    sample_input_noise_array,
    sample_va_noise,
    va_random,
)
from comparator_model.report import write_metrics_json, write_summary_md
from comparator_model.static import (
    HysteresisWaveform,
    TripMetrics,
    TripWaveform,
    compute_trip_metrics,
    hysteresis_from_concatenated_waveform,
    plot_hysteresis,
    plot_trip_sweep,
    simulate_hysteresis_sweep,
    simulate_trip_sweep,
)

# Backward-compatible alias used by early scripts.
compare_engines = compare_engine_metrics

__all__ = [
    "BenchSweepConfig",
    "CloadDelayRow",
    "CloadDelayTable",
    "CompareResult",
    "CapturePolicy",
    "ComparatorConfig",
    "ComparatorImpairmentConfig",
    "ComparatorMode",
    "ComparatorState",
    "ComparatorStepResult",
    "DelayWaveform",
    "HysteresisWaveform",
    "KickbackResult",
    "PortStyle",
    "TripMetrics",
    "TripWaveform",
    "UseCase",
    "apply_hysteresis",
    "compare_engine_metrics",
    "compare_engines",
    "comparator_decision",
    "comparator_step",
    "compute_propagation_delay",
    "compute_trip_metrics",
    "decision_to_v_out",
    "effective_differential",
    "flash_decision",
    "format_compare_table",
    "hysteresis_from_concatenated_waveform",
    "kickback_deltas",
    "kickback_from_waveform",
    "plot_delay",
    "plot_delay_vs_cload",
    "plot_hysteresis",
    "plot_trip_sweep",
    "propagation_delay_s",
    "resolve_time_s",
    "sample_input_noise",
    "sample_input_noise_array",
    "sample_va_noise",
    "va_random",
    "simulate_delay",
    "simulate_delay_vs_cload",
    "simulate_hysteresis_sweep",
    "simulate_kickback",
    "simulate_trip_sweep",
    "write_metrics_json",
    "write_summary_md",
]

__version__ = "0.1.0"
