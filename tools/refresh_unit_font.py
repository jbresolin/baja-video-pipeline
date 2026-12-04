"""Copy Roboto Condensed Medium into the worker and the review UI (the units' font).

    uv run python tools/refresh_unit_font.py <unpacked npm package folder>

Bebas Neue, the overlay's face, has no lowercase letters, so the clock's
"s" and the speed's "km/h" came out as "S" and "KM/H". João picked Roboto
Condensed, weight 500, for those units (LIVESTACK-76, design §47); the
digits stay Bebas Neue. It does not come from BajaOvrLay, so it is not
part of tools/refresh_overlay_theme.py: it comes from the npm package
@fontsource/roboto-condensed (the npm registry is reachable where GitHub
raw downloads are not). Get it and unpack it with:

    npm pack @fontsource/roboto-condensed@5.3.0
    tar -xzf fontsource-roboto-condensed-5.3.0.tgz      # makes ./package

then run this script on ./package. It writes into
worker/src/worker/overlay_theme/:

* RobotoCondensed-Medium.ttf: the package's latin 500 WOFF unpacked by
  fontTools into a plain TrueType file (same glyphs and metrics), so every
  Pillow build reads it; converted without touching the font's dates, so
  the same WOFF always gives the same bytes;
* RobotoCondensed-LICENSE.txt: the package's LICENSE, byte for byte;
* RobotoCondensed-ORIGIN.md: the package, its version and the SHA-256 of
  every source and vendored file.

The TTF and the licence are also copied, unchanged, into
review_ui/src/review_ui/overlay_theme/ for the overlay preview; a test
keeps the copies equal. The package folder is only read; nothing in it is
executed. Needs the dev dependency fonttools[woff].
"""

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
THEME_FOLDER = REPO_ROOT / "worker" / "src" / "worker" / "overlay_theme"
PREVIEW_FOLDER = REPO_ROOT / "review_ui" / "src" / "review_ui" / "overlay_theme"

PACKAGE_NAME = "@fontsource/roboto-condensed"
FONT_SOURCE = "files/roboto-condensed-latin-500-normal.woff"
LICENSE_SOURCE = "LICENSE"

FONT_TARGET = "RobotoCondensed-Medium.ttf"
LICENSE_TARGET = "RobotoCondensed-LICENSE.txt"
ORIGIN_TARGET = "RobotoCondensed-ORIGIN.md"


class NotTheFontPackageError(ValueError):
    """The folder given is not an unpacked @fontsource/roboto-condensed package."""


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_package_version(package: Path) -> str:
    """The package's version from its package.json, after checking it is the right package."""
    manifest = json.loads((package / "package.json").read_text(encoding="utf-8"))
    if manifest.get("name") != PACKAGE_NAME:
        raise NotTheFontPackageError(
            f"{package} holds {manifest.get('name')!r}, not {PACKAGE_NAME}"
        )
    return str(manifest["version"])


def convert_woff_to_ttf(source: Path, target: Path) -> None:
    """Unpack a WOFF into a plain TrueType file, byte-stable from run to run."""
    from fontTools.ttLib import TTFont  # dev dependency, only needed here

    # recalcTimestamp=False keeps the head table's date, so the same WOFF
    # gives the same TTF bytes every time (its SHA-256 in ORIGIN stays put).
    font = TTFont(source, recalcTimestamp=False)
    font.flavor = None  # plain sfnt instead of WOFF
    font.save(target)


def origin_text(version: str, rows: list[tuple[str, str, str, str]]) -> str:
    lines = [
        "# Where the units' font comes from",
        "",
        "Written by `tools/refresh_unit_font.py`; do not edit by hand.",
        "",
        f"* npm package: `{PACKAGE_NAME}` version `{version}`",
        "",
        "| Vendored file | Source path in the package | Source SHA-256 | Vendored SHA-256 |",
        "| --- | --- | --- | --- |",
    ]
    for target, source, source_hash, target_hash in rows:
        lines.append(f"| `{target}` | `{source}` | `{source_hash}` | `{target_hash}` |")
    lines += [
        "",
        "The LICENSE is a byte-for-byte copy. The TTF is the WOFF unpacked by",
        "fontTools (same glyphs and metrics, sfnt container). Roboto Condensed is",
        "under the SIL Open Font License 1.1 (`RobotoCondensed-LICENSE.txt`), as",
        "the package says; the font's own name table still points at Apache 2.0,",
        "its licence before Google moved Roboto to the OFL.",
        "",
    ]
    return "\n".join(lines)


def refresh(
    package: Path, theme_folder: Path = THEME_FOLDER, preview_folder: Path | None = None
) -> None:
    """Vendor the font and its licence into `theme_folder`, and copy them to `preview_folder`."""
    version = read_package_version(package)
    theme_folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(package / LICENSE_SOURCE, theme_folder / LICENSE_TARGET)
    convert_woff_to_ttf(package / FONT_SOURCE, theme_folder / FONT_TARGET)
    rows = [
        (
            target,
            source,
            sha256_of(package / source),
            sha256_of(theme_folder / target),
        )
        for target, source in ((FONT_TARGET, FONT_SOURCE), (LICENSE_TARGET, LICENSE_SOURCE))
    ]
    (theme_folder / ORIGIN_TARGET).write_text(origin_text(version, rows), encoding="utf-8")
    if preview_folder is not None:
        preview_folder.mkdir(parents=True, exist_ok=True)
        for target in (FONT_TARGET, LICENSE_TARGET):
            shutil.copyfile(theme_folder / target, preview_folder / target)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("package", type=Path, help="the unpacked npm package (its ./package)")
    args = parser.parse_args(argv)
    refresh(args.package, preview_folder=PREVIEW_FOLDER)
    print(f"vendored {PACKAGE_NAME} into {THEME_FOLDER} and {PREVIEW_FOLDER}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
