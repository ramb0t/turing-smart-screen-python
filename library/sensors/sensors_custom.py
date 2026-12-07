# SPDX-License-Identifier: GPL-3.0-or-later
#
# turing-smart-screen-python - a Python system monitor and library for USB-C displays like Turing Smart Screen or XuanFang
# https://github.com/mathoudebine/turing-smart-screen-python/
#
# Copyright (C) 2021 Matthieu Houdebine (mathoudebine)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

# This file allows to add custom data source as sensors and display them in System Monitor themes
# There is no limitation on how much custom data source classes can be added to this file
# See CustomDataExample theme for the theme implementation part

import glob
import math
import os
import platform
import re
import threading
import time
from abc import ABC, abstractmethod
from typing import List, Optional, Tuple

import psutil


class CustomDataSource(ABC):
    @abstractmethod
    def as_numeric(self) -> float:
        pass

    @abstractmethod
    def as_string(self) -> str:
        pass

    @abstractmethod
    def last_values(self) -> List[float]:
        pass


# Example for a custom data class that has numeric and text values
class ExampleCustomNumericData(CustomDataSource):
    last_val = [math.nan] * 10

    def as_numeric(self) -> float:
        self.value = 75.845
        self.last_val.append(self.value)
        self.last_val.pop(0)
        return self.value

    def as_string(self) -> str:
        return f'{self.value:>5.1f}%'

    def last_values(self) -> List[float]:
        return self.last_val


class ExampleCustomTextOnlyData(CustomDataSource):
    def as_numeric(self) -> float:
        pass

    def as_string(self) -> str:
        return "Python: " + platform.python_version()

    def last_values(self) -> List[float]:
        pass


# ---------------------------------------------------------------------------
# Per-core CPU load  (CpuCore00..CpuCore31)
# Background thread starts lazily on first read and polls at 1.0 s (matching
# CUSTOM.INTERVAL) so samples aren't discarded and match 1 Hz display updates.
# ---------------------------------------------------------------------------
_PERCPU_LOCK = threading.Lock()
_PERCPU_DATA: Tuple[float, ...] = ()
_PERCPU_STARTED = False


def _percpu_worker() -> None:
    psutil.cpu_percent(percpu=True)  # prime counters; first call always returns 0
    while True:
        vals = tuple(psutil.cpu_percent(interval=1.0, percpu=True))
        with _PERCPU_LOCK:
            global _PERCPU_DATA
            _PERCPU_DATA = vals


def _percpu_values() -> Tuple[float, ...]:
    global _PERCPU_STARTED
    if not _PERCPU_STARTED:
        with _PERCPU_LOCK:
            if not _PERCPU_STARTED:
                _PERCPU_STARTED = True
                threading.Thread(target=_percpu_worker, daemon=True, name="percpu-poller").start()
    return _PERCPU_DATA


class _CpuCoreBase(CustomDataSource):
    core_index: int = 0

    def as_numeric(self) -> float:
        vals = _percpu_values()
        return float(vals[self.core_index]) if self.core_index < len(vals) else 0.0

    def as_string(self) -> str:
        return f"{self.as_numeric():.0f}"

    def last_values(self) -> List[float]:
        return []


for _i in range(32):
    _cls = type(f"CpuCore{_i:02d}", (_CpuCoreBase,), {"core_index": _i})
    globals()[_cls.__name__] = _cls
del _i, _cls


# ---------------------------------------------------------------------------
# Memory in GB  (MemUsedGB, MemTotalGB)
# Framework stats.py hardcodes MB — these custom sensors provide GiB at 1 d.p.
# MemUsedGB uses (total - available) so it matches MEMORY.VIRTUAL.PERCENT_TEXT.
# MemTotalGB is cached once since physical RAM size does not change at runtime.
# ---------------------------------------------------------------------------
_MEM_TOTAL_GIB: Optional[float] = None


class MemUsedGB(CustomDataSource):
    def as_numeric(self) -> float:
        vm = psutil.virtual_memory()
        return (vm.total - vm.available) / 1_073_741_824  # bytes → GiB

    def as_string(self) -> str:
        return f"{self.as_numeric():.1f} GB"

    def last_values(self) -> List[float]:
        return []


class MemTotalGB(CustomDataSource):
    def as_numeric(self) -> float:
        global _MEM_TOTAL_GIB
        if _MEM_TOTAL_GIB is None:
            _MEM_TOTAL_GIB = psutil.virtual_memory().total / 1_073_741_824
        return _MEM_TOTAL_GIB

    def as_string(self) -> str:
        return f"{self.as_numeric():.1f} GB"

    def last_values(self) -> List[float]:
        return []


# ---------------------------------------------------------------------------
# Disk I/O speeds  (DiskReadMBs, DiskWriteMBs)
# Sums physical whole disks only (excludes dm-*, zram*, loop*, and partitions
# so LUKS/LVM/zram do not double-count I/O). Uses a 0.4 s TTL cache so read
# and write share one snapshot within a 1 s tick without reusing stale cycles.
# ---------------------------------------------------------------------------
_HIST_SZ = 120
_PHYS_DISK_RE = re.compile(r"^(nvme\d+n\d+|sd[a-z]+|hd[a-z]+|vd[a-z]+|xvd[a-z]+|mmcblk\d+)$")
_DISK_IO_LOCK = threading.Lock()
_DISK_IO_CACHE = {"ts": 0.0, "r_bytes": 0, "w_bytes": 0, "r_mbs": 0.0, "w_mbs": 0.0}
_DISK_READ_HIST: List[float] = []
_DISK_WRITE_HIST: List[float] = []
_DISK_READ_TS: float = 0.0
_DISK_WRITE_TS: float = 0.0


def _read_physical_disk_bytes() -> Tuple[int, int]:
    per = psutil.disk_io_counters(perdisk=True)
    if per:
        r_total = 0
        w_total = 0
        matched = False
        for name, io in per.items():
            if _PHYS_DISK_RE.match(name):
                r_total += io.read_bytes
                w_total += io.write_bytes
                matched = True
        if matched:
            return r_total, w_total
    io = psutil.disk_io_counters()
    return (io.read_bytes, io.write_bytes) if io else (0, 0)


def _poll_disk_io():
    with _DISK_IO_LOCK:
        now = time.monotonic()
        if now - _DISK_IO_CACHE["ts"] < 0.4:
            return
        r_bytes, w_bytes = _read_physical_disk_bytes()
        if _DISK_IO_CACHE["ts"] > 0:
            dt = now - _DISK_IO_CACHE["ts"]
            if dt > 0:
                _DISK_IO_CACHE["r_mbs"] = max(0, r_bytes - _DISK_IO_CACHE["r_bytes"]) / dt / 1_048_576
                _DISK_IO_CACHE["w_mbs"] = max(0, w_bytes - _DISK_IO_CACHE["w_bytes"]) / dt / 1_048_576
        _DISK_IO_CACHE["r_bytes"] = r_bytes
        _DISK_IO_CACHE["w_bytes"] = w_bytes
        _DISK_IO_CACHE["ts"] = now


class DiskReadMBs(CustomDataSource):
    def as_numeric(self) -> float:
        global _DISK_READ_TS
        _poll_disk_io()
        with _DISK_IO_LOCK:
            val = _DISK_IO_CACHE["r_mbs"]
            now = time.monotonic()
            if now - _DISK_READ_TS > 0.1:
                _DISK_READ_TS = now
                if len(_DISK_READ_HIST) != _HIST_SZ:
                    _DISK_READ_HIST[:] = [math.nan] * _HIST_SZ
                _DISK_READ_HIST.append(val)
                _DISK_READ_HIST.pop(0)
        return val

    def _raw(self) -> float:
        _poll_disk_io()
        return _DISK_IO_CACHE["r_mbs"]

    def as_string(self) -> str:
        return f"{self._raw():.1f}"

    def last_values(self) -> List[float]:
        with _DISK_IO_LOCK:
            return list(_DISK_READ_HIST)


class DiskWriteMBs(CustomDataSource):
    def as_numeric(self) -> float:
        global _DISK_WRITE_TS
        _poll_disk_io()
        with _DISK_IO_LOCK:
            val = _DISK_IO_CACHE["w_mbs"]
            now = time.monotonic()
            if now - _DISK_WRITE_TS > 0.1:
                _DISK_WRITE_TS = now
                if len(_DISK_WRITE_HIST) != _HIST_SZ:
                    _DISK_WRITE_HIST[:] = [math.nan] * _HIST_SZ
                _DISK_WRITE_HIST.append(val)
                _DISK_WRITE_HIST.pop(0)
        return val

    def _raw(self) -> float:
        _poll_disk_io()
        return _DISK_IO_CACHE["w_mbs"]

    def as_string(self) -> str:
        return f"{self._raw():.1f}"

    def last_values(self) -> List[float]:
        with _DISK_IO_LOCK:
            return list(_DISK_WRITE_HIST)


# ---------------------------------------------------------------------------
# Power & Fan sensors  (GpuPowerW, CpuPowerW, CpuFanRPM)
#
# GpuPowerW: NVIDIA GPU power via pynvml (nvidia-ml-py).
#   Install: pip install nvidia-ml-py
#
# CpuPowerW: AMD CPU Package Power Tracking (PPT) from the amdgpu hwmon
#   driver. Handles both the APU mW quirk (e.g. 86000) and standard hwmon µW.
#
# CpuFanRPM: Direct RPM readout from the configured CPU_FAN hwmon channel
#   (avoids sensors_python's stepped max-RPM percentage guesses).
# ---------------------------------------------------------------------------

# --- GPU power (pynvml) ---
try:
    import pynvml as _nvml
    _nvml.nvmlInit()
    _NVML_HANDLE = _nvml.nvmlDeviceGetHandleByIndex(0)
    _NVML_OK = True
except Exception:
    _NVML_OK = False
    _NVML_HANDLE = None

_GPU_MEM_TOTAL_GIB: Optional[float] = None


class GpuPowerW(CustomDataSource):
    def as_numeric(self) -> float:
        if not _NVML_OK:
            return math.nan
        try:
            return _nvml.nvmlDeviceGetPowerUsage(_NVML_HANDLE) / 1000.0  # mW → W
        except Exception:
            return math.nan

    def as_string(self) -> str:
        v = self.as_numeric()
        return f"{v:.0f} W" if not math.isnan(v) else "N/A"

    def last_values(self) -> List[float]:
        return []


# --- CPU power (amdgpu hwmon PPT) ---
_CPU_POWER_PATH: str = ""
for _hwmon_dir in glob.glob("/sys/class/hwmon/hwmon*/"):
    _name_f = os.path.join(_hwmon_dir, "name")
    if os.path.exists(_name_f):
        with open(_name_f) as _f:
            if _f.read().strip() == "amdgpu":
                _pwr_f = os.path.join(_hwmon_dir, "power1_input")
                if os.path.exists(_pwr_f):
                    _CPU_POWER_PATH = _pwr_f
                    break


class CpuPowerW(CustomDataSource):
    def as_numeric(self) -> float:
        if not _CPU_POWER_PATH:
            return math.nan
        try:
            with open(_CPU_POWER_PATH) as f:
                raw = int(f.read().strip())
            # amdgpu APU PPT reports mW on current kernels; standard hwmon ABI is µW
            return raw / 1_000_000.0 if raw > 1_000_000 else raw / 1000.0
        except Exception:
            return math.nan

    def as_string(self) -> str:
        v = self.as_numeric()
        return f"{v:.0f} W" if not math.isnan(v) else "N/A"

    def last_values(self) -> List[float]:
        return []


# --- CPU fan RPM (cached hwmon sysfs path from config.yaml CPU_FAN) ---
_CPU_FAN_PATH: Optional[str] = None


def _resolve_cpu_fan_path() -> str:
    global _CPU_FAN_PATH
    if _CPU_FAN_PATH is not None:
        return _CPU_FAN_PATH
    try:
        import library.config as _cfg
        target = _cfg.CONFIG_DATA["config"].get("CPU_FAN", "AUTO")
    except Exception:
        target = "AUTO"

    target_chip, target_fan = (target.split("/", 1) if "/" in target else (None, None))
    found = ""
    for hwmon_dir in sorted(glob.glob("/sys/class/hwmon/hwmon*/")):
        name_f = os.path.join(hwmon_dir, "name")
        if not os.path.exists(name_f):
            continue
        try:
            with open(name_f) as f:
                chip = f.read().strip()
        except OSError:
            continue
        if target_chip and chip != target_chip:
            continue
        for inp in sorted(glob.glob(os.path.join(hwmon_dir, "fan*_input"))):
            base = inp[:-len("_input")]
            label_f = base + "_label"
            label = os.path.basename(base)
            if os.path.exists(label_f):
                try:
                    with open(label_f) as f:
                        label = f.read().strip() or label
                except OSError:
                    pass
            if target_fan:
                if label == target_fan or os.path.basename(base) == target_fan:
                    found = inp
                    break
            elif "cpu" in label.lower() or "proc" in label.lower():
                found = inp
                break
        if found:
            break
    _CPU_FAN_PATH = found
    return _CPU_FAN_PATH


class CpuFanRPM(CustomDataSource):
    def as_numeric(self) -> float:
        path = _resolve_cpu_fan_path()
        if not path:
            return math.nan
        try:
            with open(path) as f:
                return float(int(f.read().strip()))
        except Exception:
            return math.nan

    def as_string(self) -> str:
        v = self.as_numeric()
        return f"{v:.0f} RPM" if not math.isnan(v) else "N/A"

    def last_values(self) -> List[float]:
        return []


# --- GPU memory in GB (GpuMemUsedGB, GpuMemTotalGB) ---
class GpuMemUsedGB(CustomDataSource):
    def as_numeric(self) -> float:
        if not _NVML_OK:
            return math.nan
        try:
            return _nvml.nvmlDeviceGetMemoryInfo(_NVML_HANDLE).used / 1_073_741_824
        except Exception:
            return math.nan

    def as_string(self) -> str:
        v = self.as_numeric()
        return f"{v:.1f} GB" if not math.isnan(v) else "N/A"

    def last_values(self) -> List[float]:
        return []


class GpuMemTotalGB(CustomDataSource):
    def as_numeric(self) -> float:
        global _GPU_MEM_TOTAL_GIB
        if _GPU_MEM_TOTAL_GIB is not None:
            return _GPU_MEM_TOTAL_GIB
        if not _NVML_OK:
            return math.nan
        try:
            _GPU_MEM_TOTAL_GIB = _nvml.nvmlDeviceGetMemoryInfo(_NVML_HANDLE).total / 1_073_741_824
            return _GPU_MEM_TOTAL_GIB
        except Exception:
            return math.nan

    def as_string(self) -> str:
        v = self.as_numeric()
        return f"{v:.1f} GB" if not math.isnan(v) else "N/A"

    def last_values(self) -> List[float]:
        return []
