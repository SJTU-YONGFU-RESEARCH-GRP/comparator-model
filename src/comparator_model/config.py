"""Configuration dataclasses for comparator behavioral macromodels."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ComparatorMode(str, Enum):
    """Comparator sampling / regeneration style."""

    CONTINUOUS = "continuous"
    CLOCKED = "clocked"
    LATCHED = "latched"


class PortStyle(str, Enum):
    """Input port convention."""

    SINGLE_ENDED = "single_ended"
    DIFFERENTIAL = "differential"


class UseCase(str, Enum):
    """Application context for threshold and reporting."""

    GENERIC = "generic"
    SAR = "sar"
    FLASH = "flash"


class CapturePolicy(str, Enum):
    """When a clocked comparator evaluates the input during replay."""

    STATIC_RAMP = "static_ramp"
    CLOCK_EDGES = "clock_edges"


@dataclass(frozen=True)
class BenchSweepConfig:
    """Default sweep ranges for static and dynamic benches."""

    vip_span_v: float = 0.2
    vip_points: int = 500
    overdrive_v: float = 10e-3
    num_periods: int = 5
    c_load_values_f: tuple[float, ...] = (
        50e-15,
        100e-15,
        200e-15,
        500e-15,
        1e-12,
    )


@dataclass(frozen=True)
class ComparatorConfig:
    """Static comparator configuration shared across engines.

    Fields:
        mode: Continuous, clocked, or latched decision style.
        port_style: Single-ended (vip vs vref) or differential (vip - vin).
        use_case: Generic, SAR slice, or flash-array comparator context.
        vref_v: Reference voltage for single-ended mode (V); midscale for flash.
        voh_v, vol_v: Output logic levels (V).
        fs_hz: Clock rate for clocked / latched modes (Hz).
        bits: Flash resolution for threshold / LSB reporting.
        flash_index: Comparator index in a flash bank (0 .. 2**bits - 2).

    Derived:
        lsb_v: ``1 / 2**bits`` (V) for flash threshold reporting.
        max_code: ``2**bits - 1``.
    """

    mode: ComparatorMode = ComparatorMode.CLOCKED
    port_style: PortStyle = PortStyle.SINGLE_ENDED
    use_case: UseCase = UseCase.GENERIC
    vref_v: float = 0.5
    voh_v: float = 1.0
    vol_v: float = 0.0
    fs_hz: float = 1.0e6
    bits: int = 10
    flash_index: int = 0

    @property
    def max_code(self) -> int:
        """Return full-scale digital code for flash reporting."""
        return (1 << self.bits) - 1

    @property
    def lsb_v(self) -> float:
        """Return ideal LSB size (V) for flash threshold reporting."""
        return 1.0 / (1 << self.bits)

    def effective_vref_v(self, index: int | None = None) -> float:
        """Return the reference threshold for comparator ``index`` (V).

        For flash use cases the threshold is distributed around ``vref_v`` using
        ``lsb_v``. Generic and SAR modes use ``vref_v`` directly.
        """
        if self.use_case != UseCase.FLASH:
            return self.vref_v
        idx = self.flash_index if index is None else index
        center = 0.5 * self.max_code
        return self.vref_v + (idx - center) * self.lsb_v


@dataclass(frozen=True)
class ComparatorImpairmentConfig:
    """Input-referred impairments and output-load macromodel parameters.

    Variation arises only from these fields (no calibration overlays).

    Fields:
        offset_v: Static input-referred offset (V).
        hysteresis_v: Hysteresis width, peak-to-peak (V).
        sigma_noise_v: Input-referred noise RMS (V).
        r_out_ohm: Output driver resistance (Ω).
        c_load_f: Programmable output load capacitance (F); affects ``t_pd``.
        t_pd_min_s: Minimum propagation delay (s).
        k_rc: RC delay scaling factor (dimensionless).
        k_od: Overdrive delay coefficient (V·s).
        v_od_min_v: Overdrive floor for delay macromodel (V).
        t_resolve_0_s: Base regeneration resolve time (s).
        k_meta: Metastability scaling (dimensionless).
        v_meta_v: Metastability voltage scale (V).
        kickback_coulombs: Charge packet injected on decision edge (C).
        cin_p_f, cin_n_f: Input capacitance for kickback mapping (F).
        threshold_offset_v: Scalar threshold offset (V).
        threshold_offsets_v: Optional per-flash-comparator offsets (V).
        noise_seed: RNG seed for input-referred noise.
    """

    offset_v: float = 0.0
    hysteresis_v: float = 0.0
    sigma_noise_v: float = 0.0
    r_out_ohm: float = 500.0
    c_load_f: float = 100e-15
    t_pd_min_s: float = 50e-12
    t_pd_lh_min_s: float = 0.0
    t_pd_hl_min_s: float = 0.0
    k_rc: float = 1.0
    k_od: float = 1e-9
    v_od_min_v: float = 1e-6
    t_resolve_0_s: float = 100e-12
    k_meta: float = 1.0
    v_meta_v: float = 1e-3
    kickback_coulombs: float = 0.0
    cin_p_f: float = 100e-15
    cin_n_f: float = 100e-15
    ib_a: float = 0.0
    ios_a: float = 0.0
    enable_temp_drift: bool = False
    tnom_c: float = 25.0
    vos_tc_v_per_c: float = 0.0
    tpd_tc_per_c: float = 0.0
    shdn_active: bool = False
    cmrr_db: float = 0.0
    vcm_nom_v: float = 0.0
    psrr_v_per_v: float = 0.0
    vs_nom_v: float = 5.0
    enable_cin: bool = False
    voh_drop_v: float = 0.0
    vol_drop_v: float = 0.0
    iq_a: float = 0.0
    iqsd_a: float = 0.0
    iq_tc_per_c: float = 0.0
    iq_vs_per_v: float = 0.0
    c_sw_f: float = 0.0
    t_shdn_on_s: float = 0.0
    t_shdn_off_s: float = 0.0
    tpd_vs_per_v: float = 0.0
    enable_live_od: bool = False
    t_od_probe_s: float = 100e-12
    enable_input_clamp: bool = False
    r_clamp_ohm: float = 100.0
    v_clamp_drop_v: float = 0.7
    tr_s: float = 1e-12
    tf_s: float = 1e-12
    threshold_offset_v: float = 0.0
    threshold_offsets_v: tuple[float, ...] | None = None
    noise_seed: int = 1

    @property
    def enabled(self) -> bool:
        """Return True if any non-ideal mechanism is active."""
        return (
            self.offset_v != 0.0
            or self.hysteresis_v > 0.0
            or self.sigma_noise_v > 0.0
            or self.kickback_coulombs != 0.0
            or self.threshold_offset_v != 0.0
            or (
                self.threshold_offsets_v is not None
                and any(v != 0.0 for v in self.threshold_offsets_v)
            )
        )

    def threshold_offset_at(self, index: int) -> float:
        """Return threshold offset for flash comparator ``index`` (V)."""
        if self.threshold_offsets_v is not None and index < len(self.threshold_offsets_v):
            return self.threshold_offsets_v[index]
        return self.threshold_offset_v

    def tau_out_s(self) -> float:
        """Return output RC time constant ``R_out * C_load`` (s)."""
        return self.r_out_ohm * self.c_load_f
