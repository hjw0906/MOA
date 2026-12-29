"""Runtime hardware auto-detector.

Never hardcodes assumed hardware specs: probes OS, CPU, RAM, disk, and NVIDIA GPU/VRAM
dynamically at runtime and produces quantization/context recommendations.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from typing import Dict, Optional, Tuple
from shared.schemas.models import HardwareProfile, PlatformType


class HardwareDetector:
    @staticmethod
    def _detect_ram_gb() -> Tuple[float, float]:
        try:
            import psutil  # type: ignore
            vm = psutil.virtual_memory()
            return round(vm.total / (1024 ** 3), 2), round(vm.available / (1024 ** 3), 2)
        except Exception:
            pass

        # Fallback for Linux /proc/meminfo
        if os.path.exists("/proc/meminfo"):
            total_kb = 0
            avail_kb = 0
            try:
                with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                    for line in fh:
                        if line.startswith("MemTotal:"):
                            total_kb = int(line.split()[1])
                        elif line.startswith("MemAvailable:"):
                            avail_kb = int(line.split()[1])
                if total_kb > 0:
                    return round(total_kb / (1024 ** 2), 2), round(avail_kb / (1024 ** 2), 2)
            except Exception:
                pass

        # Fallback for Windows via ctypes GlobalMemoryStatusEx
        if platform.system() == "Windows":
            try:
                import ctypes

                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                stat = MEMORYSTATUSEX()
                stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                    return (
                        round(stat.ullTotalPhys / (1024 ** 3), 2),
                        round(stat.ullAvailPhys / (1024 ** 3), 2),
                    )
            except Exception:
                pass

        return 0.0, 0.0

    @staticmethod
    def _detect_nvidia_gpu() -> Tuple[Optional[str], float, float]:
        nvidia_smi = shutil.which("nvidia-smi")
        if not nvidia_smi:
            return None, 0.0, 0.0
        try:
            proc = subprocess.run(
                [
                    nvidia_smi,
                    "--query-gpu=name,memory.total,memory.free",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                first_line = proc.stdout.strip().splitlines()[0]
                parts = [p.strip() for p in first_line.split(",")]
                if len(parts) >= 3:
                    name = parts[0]
                    total_gb = round(float(parts[1]) / 1024.0, 2)
                    free_gb = round(float(parts[2]) / 1024.0, 2)
                    return name, total_gb, free_gb
        except Exception:
            pass
        return None, 0.0, 0.0

    @classmethod
    def detect(cls, storage_path: str = ".") -> HardwareProfile:
        sys_name = platform.system().lower()
        plat = PlatformType.WINDOWS.value if "windows" in sys_name else PlatformType.LINUX.value
        ram_total, ram_avail = cls._detect_ram_gb()
        gpu_name, vram_total, vram_free = cls._detect_nvidia_gpu()
        try:
            disk_free = round(shutil.disk_usage(storage_path).free / (1024 ** 3), 2)
        except Exception:
            disk_free = 0.0

        return HardwareProfile(
            platform=plat,
            os_version=f"{platform.system()} {platform.release()} ({platform.version()[:40]})",
            cpu_model=platform.processor() or platform.machine() or "Unknown CPU",
            cpu_cores=os.cpu_count() or 1,
            ram_total_gb=ram_total,
            ram_available_gb=ram_avail,
            gpu_name=gpu_name,
            vram_total_gb=vram_total,
            vram_free_gb=vram_free,
            disk_free_gb=disk_free,
        )

    @staticmethod
    def recommend_pc_profile(hw: HardwareProfile) -> Dict[str, object]:
        """Recommend optimal Ollama model, quantization, and context size for detected hardware."""
        if hw.vram_total_gb >= 12.0:
            return {
                "recommended_model": "qwen3-vl:8b",
                "fallback_model": "qwen3-vl:4b",
                "quantization": "Q4_K_M",
                "num_ctx": 8192,
                "gpu_layers": -1,
                "reason": f"Detected {hw.gpu_name} ({hw.vram_total_gb}GB VRAM) — high-capacity vision model supported.",
            }
        if hw.vram_total_gb >= 7.0:
            return {
                "recommended_model": "qwen3-vl:4b",
                "fallback_model": "qwen3-vl:2b",
                "quantization": "Q4_K_M",
                "num_ctx": 4096,
                "gpu_layers": -1,
                "reason": f"Detected {hw.gpu_name} ({hw.vram_total_gb}GB VRAM) — Qwen3-VL 4B Q4_K_M (~3.3GB VRAM) leaves headroom for 4K context & vision encoder.",
            }
        if hw.vram_total_gb >= 4.0:
            return {
                "recommended_model": "qwen3-vl:2b",
                "fallback_model": "qwen2.5:3b",
                "quantization": "Q4_K_M",
                "num_ctx": 2048,
                "gpu_layers": -1,
                "reason": f"Detected {hw.gpu_name} ({hw.vram_total_gb}GB VRAM) — compact Qwen3-VL 2B recommended.",
            }
        return {
            "recommended_model": "qwen3-vl:2b",
            "fallback_model": "qwen2.5:1.5b",
            "quantization": "Q4_K_M",
            "num_ctx": 2048,
            "gpu_layers": 0,
            "reason": "No discrete NVIDIA GPU detected — CPU-only lightweight profile selected.",
        }
