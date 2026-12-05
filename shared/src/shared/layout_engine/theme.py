"""The theme: named tokens and fonts a layout draws with.

A layout never repeats a colour or a size: it names a *token* of its
theme ("token:text-muted", "token:size-name"), and the theme gives the
value. Changing the theme changes every layout that uses it. The first
theme, Ardósia, is BajaOvrLay's on-air look (its tokens.css, as JSON).

    {"name": "ardosia", "version": 1,
     "fonts": {"display": {"asset": "sha256:…", "name": "BebasNeue-Regular.ttf",
                            "licence": "SIL Open Font License 1.1"}},
     "tokens": {"text": "#f2f4f8", "size-name": "44px", "unit-size-ratio": 0.75}}

A token's value is whatever the field it is used in takes: a length, a
colour, a number. Tokens are put in place before the layout is checked
(apply_tokens), so the rest of the engine never sees one; a layout naming
a token the theme does not have is refused, with the token's name.

Fonts are assets named by content hash (shared.layout_engine.assets).
"""

import re

from pydantic import Field

from shared.layout_engine.errors import LayoutDocumentError
from shared.layout_engine.model_values import IdText, LayoutModel

TOKEN_PREFIX = "token:"
ASSET_REFERENCE = re.compile(r"^sha256:[0-9a-f]{64}$")


class ThemeFont(LayoutModel):
    """One font file: its content hash, and its name and licence for people."""

    asset: str = Field(pattern=ASSET_REFERENCE.pattern)
    name: str
    licence: str


class Theme(LayoutModel):
    """A named set of fonts and tokens."""

    name: IdText
    version: int = Field(ge=1)
    fonts: dict[IdText, ThemeFont]
    tokens: dict[str, str | int | float]


def apply_tokens(document: object, theme: Theme) -> object:
    """A copy of a JSON document with every "token:<name>" replaced by the theme's value."""
    if isinstance(document, dict):
        return {key: apply_tokens(value, theme) for key, value in document.items()}
    if isinstance(document, list):
        return [apply_tokens(value, theme) for value in document]
    if isinstance(document, str) and document.startswith(TOKEN_PREFIX):
        name = document[len(TOKEN_PREFIX) :]
        if name not in theme.tokens:
            raise LayoutDocumentError(f"the theme {theme.name!r} has no token {name!r}")
        return theme.tokens[name]
    return document
