"""The layout engine: overlays drawn from a layout file and a data document.

Start reading at README.md in this folder, then engine.py.

This file imports nothing on purpose: shared.ffmpeg uses the engine's
command-building modules, which must stay importable where Pillow is not
installed. Import what you need from its module.
"""
