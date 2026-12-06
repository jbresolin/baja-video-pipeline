"""How many 8-second pieces to give the GPU at once, from its free memory.

Measured on the test PC (RTX 5080, 2026-12-05): one piece at a time used
about 3 GB of GPU memory, and a wrapper that sent 8 at once did not fit in
16 GB. So roughly 1 GB for the model plus 2 GB per piece. More pieces at
once is a little faster, never better sounding; running out of memory
fails the clip. Hence the caution: a reserve is left for the video encoder
(NVENC) and the desktop, and never more than 4 at once.
"""

GIGABYTE = 1024**3
MEMORY_FOR_THE_MODEL_BYTES = 1 * GIGABYTE
MEMORY_PER_PIECE_BYTES = 2.5 * GIGABYTE
MEMORY_LEFT_FOR_OTHERS_BYTES = 1 * GIGABYTE
LARGEST_BATCH = 4


def batch_size_for_free_memory(free_bytes: int) -> int:
    """Pieces per batch for a GPU with `free_bytes` free: 1 on small cards, at most 4."""
    usable = free_bytes - MEMORY_FOR_THE_MODEL_BYTES - MEMORY_LEFT_FOR_OTHERS_BYTES
    pieces_that_fit = int(usable // MEMORY_PER_PIECE_BYTES)
    return max(1, min(LARGEST_BATCH, pieces_that_fit))
