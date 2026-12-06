"""Can this PC have the music pack? It needs an NVIDIA GPU with 4 GB and a recent driver.

João's answer to the brief: NVIDIA PCs only (on a CPU a 60-second clip
takes minutes). `nvidia-smi` ships with every NVIDIA driver and answers
all three questions without loading anything:

    nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits
    NVIDIA GeForce RTX 3060, 12288, 576.52

The check never raises: every way it can go wrong becomes a pt-BR sentence
the page shows instead of the install button. Passing it is not a promise
that the pack works on this card; the self-test at the end of the install
is (worker.music_pack.self_test).
"""

import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

# A "4 GB" card reports a little under 4096 MiB on some drivers.
MINIMUM_GPU_MEMORY_MIB = 3900
# The pack's PyTorch is built for CUDA 12.8, which needs driver 570 or newer.
MINIMUM_DRIVER_MAJOR_VERSION = 570
NVIDIA_SMI_TIMEOUT_SECONDS = 20
NVIDIA_SMI_QUERY = [
    "nvidia-smi",
    "--query-gpu=name,memory.total,driver_version",
    "--format=csv,noheader,nounits",
]

NO_NVIDIA_GPU = (
    "Este PC não tem uma placa de vídeo NVIDIA (ou o driver da NVIDIA não está instalado). "
    "A remoção de música só funciona em PCs com placa NVIDIA."
)
NOT_ENOUGH_MEMORY = (
    "A placa de vídeo deste PC ({name}) tem {memory_gb} GB de memória; "
    "a remoção de música precisa de pelo menos 4 GB."
)
DRIVER_TOO_OLD = (
    "O driver da NVIDIA deste PC é o {driver}; a remoção de música precisa do "
    "{minimum} ou mais novo. Atualize o driver da placa de vídeo e reinicie o Baja Worker."
)

# Runs nvidia-smi and returns its text, or None when it cannot be run or fails.
NvidiaSmiRunner = Callable[[], str | None]


@dataclass(frozen=True)
class GpuCheck:
    """`problem` is None when the pack may be installed on `gpu_name`."""

    gpu_name: str | None
    problem: str | None

    @property
    def supported(self) -> bool:
        return self.problem is None


def run_nvidia_smi() -> str | None:
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    try:
        finished = subprocess.run(
            NVIDIA_SMI_QUERY,
            capture_output=True,
            text=True,
            timeout=NVIDIA_SMI_TIMEOUT_SECONDS,
            check=False,
            creationflags=no_window,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return finished.stdout if finished.returncode == 0 else None


def _driver_major_version(driver_version: str) -> int | None:
    first_part = driver_version.split(".")[0]
    return int(first_part) if first_part.isdigit() else None


def check_gpu(run: NvidiaSmiRunner = run_nvidia_smi) -> GpuCheck:
    """Look at the PC's NVIDIA GPUs; the one with the most memory decides."""
    output = run()
    gpus = []
    for line in (output or "").splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 3 or not parts[1].isdigit():
            continue  # a warning line, not a GPU
        gpus.append((int(parts[1]), parts[0], parts[2]))
    if not gpus:
        return GpuCheck(gpu_name=None, problem=NO_NVIDIA_GPU)
    memory_mib, name, driver_version = max(gpus)
    if memory_mib < MINIMUM_GPU_MEMORY_MIB:
        memory_gb = f"{memory_mib / 1024:.0f}"
        return GpuCheck(name, NOT_ENOUGH_MEMORY.format(name=name, memory_gb=memory_gb))
    driver_major = _driver_major_version(driver_version)
    if driver_major is None or driver_major < MINIMUM_DRIVER_MAJOR_VERSION:
        problem = DRIVER_TOO_OLD.format(driver=driver_version, minimum=MINIMUM_DRIVER_MAJOR_VERSION)
        return GpuCheck(name, problem)
    return GpuCheck(gpu_name=name, problem=None)
