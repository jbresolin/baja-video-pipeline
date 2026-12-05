"""The review UI's static files (CSS, JS), always checked with the server before use.

Why: the pages link their scripts with the package version in the URL
("?v=0.3.0") so browsers would refetch after a deploy, but the version was
only bumped by hand, and a script's own imports ("./pass_clock.js") carry
no version at all. On 2026-12-04 a deployed fix to the overlay preview did
not show until a hard refresh: the browser kept using its copy.

`Cache-Control: no-cache` does not mean "do not cache": the browser keeps
its copy but asks the server each time whether it is still current
(StaticFiles answers 304 Not Modified from the file's ETag, a few hundred
bytes), and downloads again only when the file changed. So a deploy shows
on the next page load, for every file, with nothing to remember to bump.
"""

from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

REVALIDATE_EVERY_TIME = "no-cache"


class RevalidatedStaticFiles(StaticFiles):
    """StaticFiles whose every answer tells the browser to check back before reusing it."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = REVALIDATE_EVERY_TIME
        return response
