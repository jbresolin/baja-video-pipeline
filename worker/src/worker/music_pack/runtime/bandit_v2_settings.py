"""The Bandit v2 model's settings, exactly as its authors trained it.

From the original repository's configuration for the 64-band "musical"
model at 48 kHz (bandit-v2: configs/models/bandit-mus64.yaml, with
`fs: 48000` and the stems of expt/*.yaml). The published weights only fit
a model built with these very numbers, so nothing here is a tuning knob.

One trap worth a comment: the copy of this configuration in
Music-Source-Separation-Training leaves `fs` out, and the model class then
assumes 44100 Hz. The band edges depend on it, so the original 48 kHz
weights would not fit. We pass 48000 explicitly.
"""

# The sample rate the model was trained on. Audio must arrive at this rate.
SAMPLE_RATE_HZ = 48000

# The order matters: it is the order of the model's outputs.
MODEL_STEM_NAMES = ["speech", "music", "sfx"]

# The file each of the model's stems is written to ("sfx" is the paper's
# word; the rest of this project says "effects").
STEM_FILE_NAMES = {"speech": "speech.wav", "music": "music.wav", "sfx": "effects.wav"}

MODEL_ARGUMENTS = {
    "in_channels": 1,
    "stems": MODEL_STEM_NAMES,
    "fs": SAMPLE_RATE_HZ,
    "band_type": "musical",
    "n_bands": 64,
    "normalize_channel_independently": False,
    "treat_channel_as_feature": True,
    "n_sqm_modules": 8,
    "emb_dim": 128,
    "rnn_dim": 256,
    "bidirectional": True,
    "rnn_type": "GRU",
    "mlp_dim": 512,
    "hidden_activation": "Tanh",
    "hidden_activation_kwargs": None,
    "complex_mask": True,
    "use_freq_weights": True,
    "n_fft": 2048,
    "win_length": 2048,
    "hop_length": 512,
    "window_fn": "hann_window",
    "wkwargs": None,
    "power": None,
    "center": True,
    "normalized": True,
    "pad_mode": "reflect",
    "onesided": True,
}

# The model hears 8 seconds at a time (what it was trained on)...
CHUNK_SECONDS = 8.0
# ...and each piece starts 2 seconds after the previous one, so every
# moment is heard four times and the answers are averaged. More overlap
# is slower and hardly better; less leaves audible seams.
CHUNKS_PER_MOMENT = 4
