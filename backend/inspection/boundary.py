"""Loopback browser boundary and bounded JSON request buffering."""
import asyncio
import re

from starlette.responses import JSONResponse

HOST = re.compile(r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?")
MAX_BODY = 8192
UPLOAD_PATH = "/api/v1/uploads"
IMAGE_TYPES = frozenset({b"image/png", b"image/jpeg"})
JSON_TYPES = frozenset({b"application/json"})
WRITE_METHODS = {"POST", "PATCH"}


class BodyRule:
    """What a write request may carry: the largest body, the accepted content types and how long to wait for it."""

    def __init__(self, limit: int, kinds: frozenset[bytes], code: str, seconds: float):
        self.limit, self.kinds, self.code, self.seconds = limit, kinds, code, seconds


def check_declared(length: bytes, content_type: bytes, rule: BodyRule) -> None:
    """Refuse on the headers alone, before a single byte of the body is read. The type is checked first."""
    if not length.isdigit() or int(length) == 0:
        return
    if content_type not in rule.kinds:
        raise BoundaryError(415, rule.code)
    if int(length) > rule.limit:
        raise BoundaryError(413, "body_too_large")


class LocalBoundary:
    def __init__(self, app, upload_bytes: int = 12 * 1024 * 1024):
        self.app = app
        self.json_rule = BodyRule(MAX_BODY, JSON_TYPES, "json_required", 4)
        self.upload_rule = BodyRule(upload_bytes, IMAGE_TYPES, "image_required", 15)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = scope["headers"]
        hosts = [value.decode("latin1") for key, value in headers if key == b"host"]
        origins = [value.decode("latin1") for key, value in headers if key == b"origin"]
        fields = dict(headers)
        valid_host = len(hosts) == 1 and HOST.fullmatch(hosts[0])
        if not valid_host or (origins and origins != [f"http://{hosts[0]}"]):
            await self.error(403, "local_origin_required", scope, receive, send)
            return
        if fields.get(b"sec-fetch-site") not in (None, b"same-origin", b"none"):
            await self.error(403, "local_origin_required", scope, receive, send)
            return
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

        async def guarded_send(message):
            if message["type"] == "http.response.start":
                message["headers"].extend([
                    (b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"),
                    (b"cross-origin-resource-policy", b"same-origin"), (b"x-frame-options", b"DENY"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (b"content-security-policy", b"default-src 'self'; script-src 'self'; "
                     b"style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; "
                     b"base-uri 'none'; form-action 'self'"),
                    (b"cache-control", b"no-store"),
                ])
            await send(message)
        await self.app(scope, receive, guarded_send)

    @staticmethod
    async def error(status, code, scope, receive, send):
        response = JSONResponse({"code": code}, status_code=status, headers={"Cache-Control": "no-store"})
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


class BoundaryError(Exception):
    def __init__(self, status: int, code: str):
        self.status, self.code = status, code
