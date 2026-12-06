"""Separate long audio in overlapping 8-second pieces and join the answers.

The model hears a fixed length at a time. A clip is cut into pieces that
overlap; each piece is separated; where pieces overlap their answers are
averaged, with each piece counting less near its own edges (where the
model has the least context). The scheme follows `demix()` of
Music-Source-Separation-Training (MIT), written out step by step.

`plan_piece_starts` and `edge_fade_weights_list` are plain Python and are
unit-tested without PyTorch; the rest needs it.
"""

# Each piece fades in and out over this fraction of its length.
FADE_FRACTION = 0.1


def plan_piece_starts(total_samples: int, step_samples: int) -> list[int]:
    """Where each piece starts: 0, step, 2×step, ... while inside the audio."""
    if total_samples <= 0 or step_samples <= 0:
        raise ValueError("the audio and the step must both be longer than zero")
    return list(range(0, total_samples, step_samples))


def edge_fade_weights_list(piece_samples: int, fade_samples: int) -> list[float]:
    """How much each sample of a piece counts: rising at the start, falling at the end.

    Never exactly zero (the first and last weights are small but positive),
    so a sample covered by one piece only is still divided by a real number.
    """
    weights = [1.0] * piece_samples
    for index in range(fade_samples):
        ramp = (index + 1) / (fade_samples + 1)
        weights[index] = ramp
        weights[piece_samples - 1 - index] = ramp
    return weights


def separate_in_pieces(
    model, mix, *, piece_samples: int, pieces_per_moment: int, batch_size: int, device
):
    """`mix` (channels, samples) → stems (stem, channels, samples), same length.

    `model(batch)` takes (pieces, channels, piece_samples) and returns
    (pieces, stems, channels, piece_samples).
    """
    import torch

    step_samples = piece_samples // pieces_per_moment
    border_samples = piece_samples - step_samples
    original_length = mix.shape[-1]

    # Extra audio before and after, so the real start and end are heard as
    # often as the middle. Mirrored audio when there is enough of it to
    # mirror, silence for a very short clip.
    can_mirror = original_length > border_samples
    padded = torch.nn.functional.pad(
        mix, (border_samples, border_samples), mode="reflect" if can_mirror else "constant"
    )
    padded_length = padded.shape[-1]

    fade_samples = int(piece_samples * FADE_FRACTION)
    fade = torch.tensor(edge_fade_weights_list(piece_samples, fade_samples), dtype=torch.float32)

    total = None  # (stems, channels, padded_length), made once the stem count is known
    weight_total = torch.zeros(padded_length, dtype=torch.float32)
    starts = plan_piece_starts(padded_length, step_samples)

    with torch.no_grad():
        for batch_start in range(0, len(starts), batch_size):
            batch_starts = starts[batch_start : batch_start + batch_size]
            pieces = []
            real_lengths = []
            for start in batch_starts:
                piece = padded[:, start : start + piece_samples]
                real_lengths.append(piece.shape[-1])
                # The last pieces run past the end: fill them up with silence.
                missing = piece_samples - piece.shape[-1]
                pieces.append(torch.nn.functional.pad(piece, (0, missing)))
            separated = model(torch.stack(pieces).to(device)).to("cpu", torch.float32)
            if total is None:
                stem_count = separated.shape[1]
                total = torch.zeros((stem_count, *padded.shape), dtype=torch.float32)
            for index, start in enumerate(batch_starts):
                length = real_lengths[index]
                total[..., start : start + length] += separated[index, ..., :length] * fade[:length]
                weight_total[start : start + length] += fade[:length]

    averaged = total / weight_total
    without_border = averaged[..., border_samples : border_samples + original_length]
    return torch.nan_to_num(without_border, nan=0.0)
