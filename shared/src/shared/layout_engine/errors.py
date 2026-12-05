"""What can go wrong in the layout engine, as exceptions with a plain message.

Every error says what is wrong and where (the element's id, the field),
because the person reading it is editing a JSON file, not this code.
"""


class LayoutError(ValueError):
    """Base of every layout engine error."""


class LayoutDocumentError(LayoutError):
    """The layout or the theme is wrong: a bad value, an unknown reference."""


class LayoutDataError(LayoutError):
    """The data document does not fit: a value of the wrong kind for its use."""


class EngineVersionError(LayoutError):
    """The layout needs an engine version this code does not run."""


class MissingAssetError(LayoutError):
    """A font or an image the layout names is not in the asset store."""
