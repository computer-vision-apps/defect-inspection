"""The browser boundary: which hosts may talk to the app, request admission and bounded request bodies.

On your own computer only 127.0.0.1 and localhost are accepted. The public demo also accepts the host names it was
configured with, and limits how often one client may start expensive work. Every check here runs before a request
body is read or any photo is decoded.
"""
import asyncio
import ipaddress
import re
from contextlib import nullcontext
from dataclasses import dataclass

from starlette.responses import JSONResponse

from .admission import Concurrency, RateLimiter

HOST = re.compile(r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?")
MAX_BODY = 8192
UPLOAD_PATH = "/api/v1/uploads"
HEAVY = re.compile(r"/api/v1/(?:uploads|inspections|inspections/[a-f0-9]{32}/retry)")
IMAGE_TYPES = frozenset({b"image/png", b"image/jpeg"})
JSON_TYPES = frozenset({b"application/json"})
WRITE_METHODS = {"POST", "PATCH"}
HSTS = (b"strict-transport-security", b"max-age=31536000")


@dataclass(frozen=True)
class BoundaryConfig:
    upload_bytes: int = 12 * 1024 * 1024
    allowed_hosts: tuple[str, ...] = ()  # host names (no port) accepted besides 127.0.0.1 and localhost
    trusted_proxies: tuple[str, ...] = ()  # peers whose X-Forwarded-For is believed
    requests_per_minute: int | None = None  # per client, for requests that start expensive work
    public: bool = False  # served over HTTPS by a proxy: accept https origins and send HSTS
    heavy_slots: int = 4  # how many such requests may run at the same moment


class BodyRule:
    """What a write request may carry: the largest body, the accepted content types and how long to wait for it."""

    def __init__(self, limit: int, kinds: frozenset[bytes], code: str, seconds: float):
        self.limit, self.kinds, self.code, self.seconds = limit, kinds, code, seconds


class BoundaryError(Exception):
    def __init__(self, status: int, code: str):
        self.status, self.code = status, code


def check_declared(length: bytes, content_type: bytes, rule: BodyRule) -> None:
    """Refuse on the headers alone, before a single byte of the body is read. The type is checked first."""
    if not length.isdigit() or int(length) == 0:
        return
    if content_type not in rule.kinds:
        raise BoundaryError(415, rule.code)
    if int(length) > rule.limit:
        raise BoundaryError(413, "body_too_large")


def forwarded_address(value: str) -> str | None:
    """The last hop in an X-Forwarded-For list, the address the trusted proxy itself saw. None if not an address."""
    try:
        return str(ipaddress.ip_address(value.rsplit(",", 1)[-1].strip()))
    except ValueError:
        return None


class LocalBoundary:
    def __init__(self, app, config: BoundaryConfig | None = None):
        self.app, self.config = app, config or BoundaryConfig()
        self.json_rule = BodyRule(MAX_BODY, JSON_TYPES, "json_required", 4)
        self.upload_rule = BodyRule(self.config.upload_bytes, IMAGE_TYPES, "image_required", 15)
        per_minute = self.config.requests_per_minute
        self.limiter = RateLimiter(per_minute) if per_minute else None
        self.gate = Concurrency(self.config.heavy_slots)

    def screen(self, headers: list[tuple[bytes, bytes]]) -> bool:
        """True when the Host, Origin and Fetch Metadata headers say the request comes from our own pages."""
        hosts = [value.decode("latin1").lower() for key, value in headers if key == b"host"]
        origins = [value.decode("latin1").lower() for key, value in headers if key == b"origin"]
        fetch_site = dict(headers).get(b"sec-fetch-site")
        if len(hosts) != 1 or fetch_site not in (None, b"same-origin", b"none"):
            return False
        host = hosts[0]
        if not (HOST.fullmatch(host) or host.rsplit(":", 1)[0] in self.config.allowed_hosts
                or host in self.config.allowed_hosts):
            return False
        schemes = ("http", "https") if self.config.public else ("http",)
        return not origins or origins in [[f"{scheme}://{host}"] for scheme in schemes]

    def client(self, scope, headers: dict[bytes, bytes]) -> str:
        peer = scope["client"][0] if scope.get("client") else "unknown"
        if peer in self.config.trusted_proxies:
            forwarded = forwarded_address(headers.get(b"x-forwarded-for", b"").decode("latin1"))
            if forwarded:
                return forwarded
        return peer

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if not self.screen(scope["headers"]):
            await self.error(403, "local_origin_required", scope, receive, send)
            return
        fields = dict(scope["headers"])
        heavy = scope["method"] == "POST" and HEAVY.fullmatch(scope["path"]) is not None
        if heavy and self.limiter and not self.limiter.allow(self.client(scope, fields)):
            wait = self.limiter.retry_after(self.client(scope, fields))
            await self.error(429, "rate_limited", scope, receive, send, headers={"Retry-After": str(wait)})
            return
        with self.gate.slot() if heavy else nullcontext(True) as taken:
            if not taken:
                await self.error(429, "busy", scope, receive, send, headers={"Retry-After": "2"})
                return
            await self.serve(scope, receive, send, fields)

    async def serve(self, scope, receive, send, fields):
        if scope["method"] in WRITE_METHODS:
            try:
                rule = self.upload_rule if scope["path"] == UPLOAD_PATH else self.json_rule
                receive = await self.read_body(fields, receive, rule)
            except BoundaryError as exc:
                await self.error(exc.status, exc.code, scope, receive, send)
                return
            except TimeoutError:
                await self.error(408, "body_timeout", scope, receive, send)
                return
        extra = [HSTS] if self.config.public else []

        async def guarded_send(message):
            if message["type"] == "http.response.start":
                message["headers"].extend([
                    (b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"),
                    (b"cross-origin-resource-policy", b"same-origin"), (b"x-frame-options", b"DENY"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (b"content-security-policy", b"default-src 'self'; script-src 'self'; "
                     b"style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; "
                     b"base-uri 'none'; form-action 'self'"),
                    (b"cache-control", b"no-store"), *extra,
                ])
            await send(message)
        await self.app(scope, receive, guarded_send)

    @staticmethod
    async def error(status, code, scope, receive, send, *, headers=None):
        response = JSONResponse({"code": code}, status_code=status,
                                headers={"Cache-Control": "no-store", **(headers or {})})
        await response(scope, receive, send)

    @staticmethod
    async def read_body(fields, receive, rule: BodyRule):
        if fields.get(b"content-encoding") not in (None, b"identity"):
            raise BoundaryError(415, "unsupported_encoding")
        content_type = fields.get(b"content-type", b"").split(b";")[0].strip().lower()
        check_declared(fields.get(b"content-length", b"0"), content_type, rule)
        buffer = bytearray()
        async with asyncio.timeout(rule.seconds):
            while True:
                message = await receive()
                if message["type"] != "http.request":
                    raise BoundaryError(400, "invalid_request")
                packet = message.get("body", b"")
                if len(buffer) + len(packet) > rule.limit:
                    raise BoundaryError(413, "body_too_large")
                buffer.extend(packet)
                if not message.get("more_body"):
                    break
        if buffer and content_type not in rule.kinds:
            raise BoundaryError(415, rule.code)
        consumed = False

        async def replay():
            nonlocal consumed
            if consumed:
                return await receive()
            consumed = True
            return {"type": "http.request", "body": bytes(buffer), "more_body": False}
        return replay
