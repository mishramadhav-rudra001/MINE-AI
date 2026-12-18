"""Lightweight Windows hardware monitoring service using psutil and Win32 Registry/WMI."""

from __future__ import annotations

import asyncio
import logging
import platform
import socket
import subprocess
import time
import winreg
from typing import Any

import psutil

from core.models import HardwareSnapshot

logger = logging.getLogger("meeranvi.hardware")


class HardwareMonitorService:
    """Collects CPU, RAM, GPU, storage, network, battery, temperature, and OS telemetry."""

    def __init__(self) -> None:
        self._cpu_name: str | None = None
        self._gpu_info: tuple[str, str, float, str] | None = None
        self._last_net = psutil.net_io_counters()
        self._last_net_time = time.monotonic()

    def _get_cpu_name(self) -> str:
        if self._cpu_name is not None:
            return self._cpu_name
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                self._cpu_name = str(val).strip()
                return self._cpu_name
        except Exception:
            self._cpu_name = platform.processor() or "Unknown CPU"
            return self._cpu_name

    def _get_gpu_info(self) -> tuple[str, str, float, str]:
        if self._gpu_info is not None:
            return self._gpu_info
        name = "Unknown GPU"
        driver = ""
        vram_gb = 0.0
        note = ""
        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_VideoController | Select-Object -First 1 Name,DriverVersion,AdapterRAM | ConvertTo-Json",
                ],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                import json

                info = json.loads(proc.stdout)
                if isinstance(info, list) and info:
                    info = info[0]
                name = str(info.get("Name") or name)
                driver = str(info.get("DriverVersion") or "")
                ram_bytes = int(info.get("AdapterRAM") or 0)
                if ram_bytes > 0:
                    vram_gb = round(ram_bytes / (1024**3), 2)
                if "610" in name:
                    note = "Legacy Fermi GPU (cloud/CPU-light inference active)"
        except Exception as exc:
            logger.debug("GPU WMI probe fallback: %s", exc)
            note = "Live GPU utilization not exposed by legacy driver"
        self._gpu_info = (name, driver, vram_gb, note)
        return self._gpu_info

    @staticmethod
    def _probe_temperatures() -> tuple[dict[str, float], str]:
        temps: dict[str, float] = {}
        if hasattr(psutil, "sensors_temperatures"):
            try:
                raw = psutil.sensors_temperatures() or {}
                for chip, entries in raw.items():
                    for idx, e in enumerate(entries):
                        label = e.label or f"{chip}_{idx}"
                        if e.current:
                            temps[label] = round(float(e.current), 1)
            except Exception:
                pass
        if temps:
            return temps, ""
        return {}, "Thermal sensors require elevated WMI or sensor driver on Windows 10"

    def snapshot_sync(self) -> HardwareSnapshot:
        cpu_pct = psutil.cpu_percent(interval=None)
        per_core = psutil.cpu_percent(interval=None, percpu=True)
        freq = psutil.cpu_freq()
        vm = psutil.virtual_memory()

        disks: list[dict[str, Any]] = []
        for part in psutil.disk_partitions(all=False):
            if "cdrom" in part.opts.lower() or not part.fstype:
                continue
            try:
                usage = psutil.disk_usage(part.mountpoint)
                disks.append(
                    {
                        "drive": part.mountpoint,
                        "fstype": part.fstype,
                        "total_gb": round(usage.total / (1024**3), 2),
                        "used_gb": round(usage.used / (1024**3), 2),
                        "free_gb": round(usage.free / (1024**3), 2),
                        "percent": round(usage.percent, 1),
                    }
                )
            except OSError:
                continue

        now = time.monotonic()
        net = psutil.net_io_counters()
        dt = max(0.1, now - self._last_net_time)
        up_kbps = max(0.0, ((net.bytes_sent - self._last_net.bytes_sent) / 1024.0) / dt)
        down_kbps = max(0.0, ((net.bytes_recv - self._last_net.bytes_recv) / 1024.0) / dt)
        self._last_net = net
        self._last_net_time = now

        batt = psutil.sensors_battery()
        if batt is not None:
            batt_pct: float | None = round(float(batt.percent), 1)
            batt_plugged: bool | None = bool(batt.power_plugged)
            batt_note = "Charging / AC" if batt.power_plugged else "On Battery"
        else:
            batt_pct = None
            batt_plugged = None
            batt_note = "Desktop AC Power (No Battery)"

        temps, temp_note = self._probe_temperatures()
        gpu_name, gpu_driver, gpu_vram, gpu_note = self._get_gpu_info()
        boot_time = psutil.boot_time()

        return HardwareSnapshot(
            os_name=f"{platform.system()} {platform.release()}",
            os_version=platform.version(),
            hostname=socket.gethostname(),
            uptime_seconds=round(time.time() - boot_time, 0),
            cpu_name=self._get_cpu_name(),
            cpu_cores_physical=psutil.cpu_count(logical=False) or 0,
            cpu_cores_logical=psutil.cpu_count(logical=True) or 0,
            cpu_percent=round(cpu_pct, 1),
            cpu_per_core=[round(c, 1) for c in per_core],
            cpu_freq_mhz=round(freq.current, 0) if freq else 0.0,
            ram_total_gb=round(vm.total / (1024**3), 2),
            ram_used_gb=round(vm.used / (1024**3), 2),
            ram_available_gb=round(vm.available / (1024**3), 2),
            ram_percent=round(vm.percent, 1),
            gpu_name=gpu_name,
            gpu_driver=gpu_driver,
            gpu_vram_gb=gpu_vram,
            gpu_note=gpu_note,
            disks=disks,
            network_sent_mb=round(net.bytes_sent / (1024**2), 2),
            network_recv_mb=round(net.bytes_recv / (1024**2), 2),
            network_up_kbps=round(up_kbps, 1),
            network_down_kbps=round(down_kbps, 1),
            battery_percent=batt_pct,
            battery_plugged=batt_plugged,
            battery_note=batt_note,
            temperatures=temps,
            temperature_note=temp_note,
        )

    async def snapshot(self) -> HardwareSnapshot:
        return await asyncio.to_thread(self.snapshot_sync)

    @staticmethod
    def format_summary(snap: HardwareSnapshot) -> str:
        disk_str = ", ".join(
            f"{d['drive']} {d['free_gb']}GB free/{d['total_gb']}GB ({d['percent']}%)"
            for d in snap.disks
        )
        return (
            f"OS: {snap.os_name} ({snap.os_version}) | Host: {snap.hostname}\n"
            f"CPU: {snap.cpu_name} — {snap.cpu_percent}% usage ({snap.cpu_cores_physical}C/{snap.cpu_cores_logical}T @ {snap.cpu_freq_mhz:.0f} MHz)\n"
            f"RAM: {snap.ram_used_gb}/{snap.ram_total_gb} GB ({snap.ram_percent}%)\n"
            f"GPU: {snap.gpu_name} ({snap.gpu_vram_gb} GB VRAM)\n"
            f"Storage: {disk_str}\n"
            f"Network: Up {snap.network_up_kbps:.1f} KB/s | Down {snap.network_down_kbps:.1f} KB/s\n"
            f"Power: {snap.battery_note}"
        )
