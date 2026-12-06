"""Read the published Bandit v2 checkpoint and find the model's weights in it.

The file on Zenodo is a PyTorch Lightning "checkpoint": a pickled
dictionary holding the weights under "state_dict" plus the authors'
training settings, optimizer state and so on. Two problems, solved here:

1. A pickle can name any Python class, and loading it normally imports
   and runs that code. PyTorch's safe mode (`weights_only=True`) refuses
   files that name classes it does not know, and this file may name the
   authors' configuration classes (omegaconf), which the pack does not
   even install. So when the safe mode refuses, the file is read again
   with every class that is not plain PyTorch/NumPy data replaced by an
   inert placeholder: the weights come out, the rest is ignored, and no
   foreign code runs. (The file's SHA-256 was checked at install, too.)

2. Inside the training program the model was an attribute called `model`,
   so every weight's name starts with "model."; some PyTorch versions also
   add "_orig_mod." for a compiled module. Both are removed so the names
   match a freshly built model. Anything else in the dictionary (loss or
   metric state) is not a model weight and is left out.

`model_weights_from` needs no PyTorch, so it is unit-tested everywhere;
`read_checkpoint` needs it and is imported lazily.
"""

import pickle

MODEL_PREFIX = "model."
COMPILED_MODULE_MARKER = "_orig_mod."
# Modules whose classes are plain data containers a checkpoint legitimately uses.
TRUSTED_MODULE_ROOTS = {"torch", "numpy", "collections", "_codecs"}
TRUSTED_BUILTINS = {
    "set", "frozenset", "list", "dict", "tuple", "int", "float", "bool",
    "str", "bytes", "bytearray", "complex", "slice", "range",
}  # fmt: skip


class CheckpointError(Exception):
    """The checkpoint is not what the model needs; the message says how."""


class IgnoredObject:
    """Stands in for any object of a class we refuse to import.

    It accepts whatever the pickle does to it (build it, set its state, add
    items) and remembers nothing.
    """

    def __init__(self, *args, **kwargs) -> None:
        pass

    def __call__(self, *args, **kwargs):
        return IgnoredObject()

    def __setstate__(self, state) -> None:
        pass

    def __setitem__(self, key, value) -> None:
        pass

    def append(self, item) -> None:
        pass

    def extend(self, items) -> None:
        pass

    def add(self, item) -> None:
        pass

    def update(self, *args, **kwargs) -> None:
        pass


class DataOnlyUnpickler(pickle.Unpickler):
    """An unpickler that builds PyTorch/NumPy data and ignores every other class."""

    def find_class(self, module_name: str, name: str):
        root = module_name.split(".")[0]
        if root in TRUSTED_MODULE_ROOTS:
            return super().find_class(module_name, name)
        if root in ("builtins", "__builtin__") and name in TRUSTED_BUILTINS:
            return super().find_class(module_name, name)
        return IgnoredObject


class _DataOnlyPickle:
    """What `torch.load(pickle_module=...)` expects: a module-like object."""

    Unpickler = DataOnlyUnpickler
    load = staticmethod(pickle.load)
    dump = staticmethod(pickle.dump)
    __name__ = "data_only_pickle"


def read_checkpoint(path: str):
    """The checkpoint's top-level dictionary, with no foreign code run."""
    import torch

    try:
        return torch.load(path, map_location="cpu", weights_only=True)
    except pickle.UnpicklingError:
        # The file names classes PyTorch's safe mode does not know (see the
        # module text): read the data, ignore those classes.
        return torch.load(
            path, map_location="cpu", weights_only=False, pickle_module=_DataOnlyPickle
        )


def model_weights_from(checkpoint) -> dict:
    """The model's weights, named as a freshly built model names them."""
    if not isinstance(checkpoint, dict):
        raise CheckpointError("the checkpoint is not a dictionary")
    weights = checkpoint.get("state_dict", checkpoint)
    if not isinstance(weights, dict) or not weights:
        raise CheckpointError("the checkpoint has no weights ('state_dict' is missing or empty)")
    inside_model = {
        name[len(MODEL_PREFIX) :]: tensor
        for name, tensor in weights.items()
        if isinstance(name, str) and name.startswith(MODEL_PREFIX)
    }
    # A file that holds a bare model (no "model." prefix anywhere) is used as it is.
    chosen = inside_model or {name: tensor for name, tensor in weights.items()}
    return {name.replace(COMPILED_MODULE_MARKER, ""): tensor for name, tensor in chosen.items()}
