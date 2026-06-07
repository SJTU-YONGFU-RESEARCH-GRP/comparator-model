"""Waveform I/O for multi-engine comparator captures."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from numpy.typing import NDArray

WAVEFORM_COLUMNS = ("time", "vip", "vin", "clk", "v_out", "v_diff")


def clock_pulse_waveform(
    time: NDArray[np.float64],
    fs_hz: float,
    *,
    duty_cycle: float = 0.5,
) -> NDArray[np.float64]:
    """Return a square clock with period ``1/fs_hz``."""
    period = 1.0 / fs_hz
    phase = np.mod(time, period) / period
    return np.where(phase < duty_cycle, 1.0, 0.0)


def rising_edge_indices(
    clk: NDArray[np.float64],
    *,
    threshold: float = 0.5,
) -> NDArray[np.int64]:
    """Return sample indices of rising clock edges."""
    return np.where((clk[1:] > threshold) & (clk[:-1] <= threshold))[0] + 1


def write_waveform_csv(
    path: Path,
    data: dict[str, NDArray[np.float64]] | None = None,
    *,
    time_s: NDArray[np.float64] | None = None,
    vip_v: NDArray[np.float64] | None = None,
    vin_v: NDArray[np.float64] | None = None,
    clk: NDArray[np.float64] | None = None,
    v_out_v: NDArray[np.float64] | None = None,
    v_diff_v: NDArray[np.float64] | None = None,
) -> None:
    """Write a simulation waveform to CSV.

    Accepts either a column dict (``time``, ``vip``, …) or keyword arrays
    (``time_s``, ``vip_v``, …) for bench scripts.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if data is not None:
        columns = [name for name in WAVEFORM_COLUMNS if name in data]
        matrix = np.column_stack([data[name] for name in columns])
        header = ",".join(columns)
        np.savetxt(path, matrix, delimiter=",", header=header, comments="")
        return

    if time_s is None or vip_v is None:
        msg = "write_waveform_csv requires ``data`` or ``time_s`` and ``vip_v``."
        raise ValueError(msg)

    n = len(time_s)
    payload = {
        "time": time_s,
        "vip": vip_v,
        "vin": np.zeros(n, dtype=np.float64) if vin_v is None else vin_v,
        "clk": np.zeros(n, dtype=np.float64) if clk is None else clk,
        "v_out": np.zeros(n, dtype=np.float64) if v_out_v is None else v_out_v,
        "v_diff": np.zeros(n, dtype=np.float64) if v_diff_v is None else v_diff_v,
    }
    write_waveform_csv(path, payload)


def read_waveform_csv(path: Path) -> dict[str, NDArray[np.float64]]:
    """Read a simulation waveform CSV."""
    table = np.genfromtxt(path, delimiter=",", names=True)
    return {name: np.asarray(table[name], dtype=np.float64) for name in table.dtype.names}


def read_waveform_wrdata(
    path: Path,
    *,
    analog_signal: str = "v_out",
) -> dict[str, NDArray[np.float64]]:
    """Read an ngspice ``wrdata`` file written with ``wr_singlescale``.

    Expected columns: ``time``, ``vip``, optional ``vin``, ``clk``, output probe.
    """
    table = np.loadtxt(path)
    if table.ndim == 1:
        table = table.reshape(1, -1)
    if table.shape[1] < 3:
        msg = f"Expected at least 3 columns in wrdata file, got {table.shape[1]}."
        raise ValueError(msg)

    time = table[:, 0]
    vip = table[:, 1]
    result: dict[str, NDArray[np.float64]] = {"time": time, "vip": vip}
    ncol = table.shape[1]
    if ncol >= 5:
        result["vin"] = table[:, 2]
        result["clk"] = table[:, 3]
        result[analog_signal] = table[:, 4]
    elif ncol == 4:
        if analog_signal == "v_out":
            result["vin"] = table[:, 2]
            result[analog_signal] = table[:, 3]
        else:
            result["clk"] = table[:, 2]
            result[analog_signal] = table[:, 3]
    else:
        result[analog_signal] = table[:, 2]
        if len(time) > 1:
            dt = float(np.median(np.diff(time)))
            phase = np.round(time / dt).astype(np.int64)
            result["clk"] = np.where(phase % 2 == 0, 0.0, 1.0)
        else:
            result["clk"] = np.zeros_like(time)
    return result


def package_root() -> Path:
    """Return the comparator-model repository root."""
    return Path(__file__).resolve().parents[2]
