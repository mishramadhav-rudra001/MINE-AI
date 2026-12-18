"""Live Hardware Dashboard panel for MEERANVI AI."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.models import HardwareSnapshot


class HardwarePanel(QWidget):
    """Displays real-time CPU, RAM, GPU, storage, network, battery, temperature, and OS metrics."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)

        header = QLabel("System Hardware Telemetry")
        header.setStyleSheet("font-size: 18px; font-weight: 700; color: #38BDF8;")
        root.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        container = QWidget()
        self.grid = QGridLayout(container)
        self.grid.setSpacing(14)

        # OS Card
        os_box = QGroupBox("Operating System")
        os_lay = QVBoxLayout(os_box)
        self.lbl_os = QLabel("Loading...")
        self.lbl_uptime = QLabel("")
        os_lay.addWidget(self.lbl_os)
        os_lay.addWidget(self.lbl_uptime)
        self.grid.addWidget(os_box, 0, 0)

        # GPU Card
        gpu_box = QGroupBox("Graphics (GPU)")
        gpu_lay = QVBoxLayout(gpu_box)
        self.lbl_gpu = QLabel("Detecting...")
        self.lbl_gpu_note = QLabel("")
        self.lbl_gpu_note.setStyleSheet("color: #94A3B8; font-size: 12px;")
        self.lbl_gpu_note.setWordWrap(True)
        gpu_lay.addWidget(self.lbl_gpu)
        gpu_lay.addWidget(self.lbl_gpu_note)
        self.grid.addWidget(gpu_box, 0, 1)

        # CPU Card
        cpu_box = QGroupBox("Processor (CPU)")
        cpu_lay = QVBoxLayout(cpu_box)
        self.lbl_cpu = QLabel("Loading...")
        self.bar_cpu = QProgressBar()
        self.lbl_cores = QLabel("")
        self.lbl_cores.setStyleSheet("color: #94A3B8; font-size: 12px;")
        self.lbl_cores.setWordWrap(True)
        cpu_lay.addWidget(self.lbl_cpu)
        cpu_lay.addWidget(self.bar_cpu)
        cpu_lay.addWidget(self.lbl_cores)
        self.grid.addWidget(cpu_box, 1, 0)

        # RAM Card
        ram_box = QGroupBox("Memory (RAM)")
        ram_lay = QVBoxLayout(ram_box)
        self.lbl_ram = QLabel("Loading...")
        self.bar_ram = QProgressBar()
        self.lbl_ram_detail = QLabel("")
        self.lbl_ram_detail.setStyleSheet("color: #94A3B8; font-size: 12px;")
        ram_lay.addWidget(self.lbl_ram)
        ram_lay.addWidget(self.bar_ram)
        ram_lay.addWidget(self.lbl_ram_detail)
        self.grid.addWidget(ram_box, 1, 1)

        # Network & Power Card
        net_box = QGroupBox("Network, Power & Thermals")
        net_lay = QVBoxLayout(net_box)
        self.lbl_net = QLabel("Up: 0 KB/s | Down: 0 KB/s")
        self.lbl_power = QLabel("Power: Detecting...")
        self.lbl_temp = QLabel("Temperatures: Probing...")
        self.lbl_temp.setWordWrap(True)
        self.lbl_temp.setStyleSheet("color: #94A3B8; font-size: 12px;")
        net_lay.addWidget(self.lbl_net)
        net_lay.addWidget(self.lbl_power)
        net_lay.addWidget(self.lbl_temp)
        self.grid.addWidget(net_box, 2, 0, 1, 2)

        # Storage Card
        disk_box = QGroupBox("Storage Drives")
        self.disk_lay = QVBoxLayout(disk_box)
        self._disk_widgets: dict[str, tuple[QLabel, QProgressBar]] = {}
        self.grid.addWidget(disk_box, 3, 0, 1, 2)

        self.grid.setRowStretch(4, 1)
        scroll.setWidget(container)
        root.addWidget(scroll)

    def update_snapshot(self, snap: HardwareSnapshot) -> None:
        hours = int(snap.uptime_seconds // 3600)
        mins = int((snap.uptime_seconds % 3600) // 60)
        self.lbl_os.setText(f"{snap.os_name} (Build {snap.os_version}) • Host: {snap.hostname}")
        self.lbl_uptime.setText(f"System Uptime: {hours}h {mins}m")

        self.lbl_gpu.setText(f"{snap.gpu_name} ({snap.gpu_vram_gb:.1f} GB VRAM)")
        self.lbl_gpu_note.setText(
            f"Driver: {snap.gpu_driver or 'N/A'}"
            + (f" — {snap.gpu_note}" if snap.gpu_note else "")
        )

        self.lbl_cpu.setText(
            f"{snap.cpu_name} ({snap.cpu_cores_physical}C/{snap.cpu_cores_logical}T @ {snap.cpu_freq_mhz:.0f} MHz)"
        )
        self.bar_cpu.setValue(int(snap.cpu_percent))
        self.bar_cpu.setFormat(f"{snap.cpu_percent:.1f}%")
        core_str = "  ".join(f"C{i}:{v:.0f}%" for i, v in enumerate(snap.cpu_per_core))
        self.lbl_cores.setText(core_str)

        self.lbl_ram.setText(f"{snap.ram_used_gb:.2f} GB / {snap.ram_total_gb:.2f} GB used")
        self.bar_ram.setValue(int(snap.ram_percent))
        self.bar_ram.setFormat(f"{snap.ram_percent:.1f}%")
        self.lbl_ram_detail.setText(f"Available: {snap.ram_available_gb:.2f} GB")

        self.lbl_net.setText(
            f"Network Rate: ↑ {snap.network_up_kbps:.1f} KB/s  |  ↓ {snap.network_down_kbps:.1f} KB/s   "
            f"(Session Total: ↑ {snap.network_sent_mb:.1f} MB / ↓ {snap.network_recv_mb:.1f} MB)"
        )
        if snap.battery_percent is not None:
            self.lbl_power.setText(f"Battery: {snap.battery_percent:.0f}% ({snap.battery_note})")
        else:
            self.lbl_power.setText(f"Power: {snap.battery_note}")

        if snap.temperatures:
            t_str = ", ".join(f"{k}: {v}°C" for k, v in snap.temperatures.items())
            self.lbl_temp.setText(f"Temperatures: {t_str}")
        else:
            self.lbl_temp.setText(f"Temperatures: {snap.temperature_note}")

        for d in snap.disks:
            drive = str(d["drive"])
            if drive not in self._disk_widgets:
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(0, 2, 0, 2)
                lbl = QLabel()
                lbl.setMinimumWidth(260)
                bar = QProgressBar()
                row_l.addWidget(lbl)
                row_l.addWidget(bar, 1)
                self.disk_lay.addWidget(row_w)
                self._disk_widgets[drive] = (lbl, bar)
            lbl, bar = self._disk_widgets[drive]
            lbl.setText(
                f"{drive} ({d['fstype']}) — {d['free_gb']} GB free / {d['total_gb']} GB"
            )
            bar.setValue(int(d["percent"]))
            bar.setFormat(f"{d['percent']:.1f}%")
