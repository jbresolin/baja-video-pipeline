# Where the units' font comes from

Written by `tools/refresh_unit_font.py`; do not edit by hand.

* npm package: `@fontsource/roboto-condensed` version `5.3.0`

| Vendored file | Source path in the package | Source SHA-256 | Vendored SHA-256 |
| --- | --- | --- | --- |
| `RobotoCondensed-Medium.ttf` | `files/roboto-condensed-latin-500-normal.woff` | `72dc40e4e919012cc501bde9a73784f2fecf23c654d620f174fd647d16fe339f` | `1ff3956cd44d5988d65215d463dae7fb76a40f08c04bb18495e47a41888ae3cf` |
| `RobotoCondensed-LICENSE.txt` | `LICENSE` | `82baba1bc6be17e47b138e90ab99ad134168f931282b68bc560102ab1db743c1` | `82baba1bc6be17e47b138e90ab99ad134168f931282b68bc560102ab1db743c1` |

The LICENSE is a byte-for-byte copy. The TTF is the WOFF unpacked by
fontTools (same glyphs and metrics, sfnt container). Roboto Condensed is
under the SIL Open Font License 1.1 (`RobotoCondensed-LICENSE.txt`), as
the package says; the font's own name table still points at Apache 2.0,
its licence before Google moved Roboto to the OFL.
