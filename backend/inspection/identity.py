"""Who is asking: the opaque per-browser cookie, reduced to a hash that owns every saved record."""
import hashlib
import re
from typing import Annotated

from fastapi import Depends, Request
from pydantic import StringConstraints

from .store import Denied

COOKIE = "cv06_owner"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


def cookie(request: Request) -> str | None:
    values = [part.strip().partition("=")[2] for raw in request.headers.getlist("cookie")
              for part in raw.split(";") if part.strip().partition("=")[0] == COOKIE]
    if len(values) > 1:
        raise Denied(400, "ambiguous_session")
    return values[0] if values and TOKEN.fullmatch(values[0]) else None


def identity(request: Request) -> str:
    token = cookie(request)
    if token is None:
        raise Denied(401, "session_required")
    return hashlib.sha256(token.encode("ascii")).hexdigest()


Owner = Annotated[str, Depends(identity)]
