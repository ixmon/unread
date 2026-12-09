"""Unread Atlas social thumbnail resizer (unread-atlas-og-image).

Event: Lambda Function URL payload v2 (rawPath, queryStringParameters).
Return: JPEG body, base64-encoded, Content-Type image/jpeg.

URL scheme:
  /og/atlas/media/<id>/<width>.jpg[?w=1200|600][&v=...]
      → S3 key atlas/media/<id>/<width>.jpg (png/webp sources also allowed)
  /og/default.jpg  or  /og/og.jpg  → S3 key og.jpg
  /og/og.png                        → S3 key og.png

`w` is an allowlist (600, 1200); default 1200. Height is w * 630/1200.
The image is center-cropped to that box and encoded as JPEG quality 85.
A missing article source falls back to og.jpg. Disallowed paths or `w` values
return 400. apply_branding() is a no-op hook for a future logo or watermark.
"""
from __future__ import annotations

import base64
import io
import os
import re
import urllib.parse

import boto3
from botocore.exceptions import ClientError
from PIL import Image

ALLOWED_W = {600, 1200}
DEFAULT_W = 1200
TARGET_H_FOR_1200 = 630
JPEG_QUALITY = 85
MAX_BODY = 6 * 1024 * 1024
FALLBACK_KEY = "og.jpg"

# Exact source keys only: no traversal, no other prefixes.
_MEDIA_KEY = re.compile(
    r"^atlas/media/([a-z0-9][a-z0-9._-]*)/([0-9]{2,5})\.(jpg|jpeg|png|webp)$"
)
_DEFAULT_NAMES = {"default.jpg": "og.jpg", "og.jpg": "og.jpg", "og.png": "og.png"}

_s3 = None


def _client():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3


def target_height(width: int) -> int:
    return round(width * TARGET_H_FOR_1200 / DEFAULT_W)


def resolve_source_key(raw_path: str) -> str | None:
    """Map /og/<path> to an allowed S3 key, or None if the path is disallowed."""
    path = urllib.parse.unquote(raw_path or "")
    path = path.split("?", 1)[0]
    if "\\" in path or "\x00" in path or ".." in path or "//" in path or "%" in path:
        return None
    if path.startswith("/og/"):
        rest = path[len("/og/"):]
    elif path.startswith("/"):
        rest = path[1:]
    else:
        rest = path
    if not rest or rest.startswith("/") or rest.endswith("/"):
        return None
    if rest in _DEFAULT_NAMES:
        return _DEFAULT_NAMES[rest]
    if _MEDIA_KEY.fullmatch(rest):
        return rest
    return None


def parse_width(qs) -> int | None:
    """Return an allowed width, or None if `w` is present and not allowed."""
    if not qs:
        return DEFAULT_W
    w_raw = qs.get("w")
    if w_raw is None or w_raw == "":
        return DEFAULT_W
    if not str(w_raw).isdigit():
        return None
    w = int(w_raw)
    return w if w in ALLOWED_W else None


def apply_branding(im: Image.Image) -> Image.Image:
    """Hook for a future logo or watermark. Must return an RGB image of the same size."""
    return im


def fit_crop(im: Image.Image, width: int, height: int) -> Image.Image:
    src = im.convert("RGB")
    sw, sh = src.size
    if sw < 1 or sh < 1:
        raise ValueError("empty image")
    scale = max(width / sw, height / sh)
    nw = max(1, round(sw * scale))
    nh = max(1, round(sh * scale))
    if (nw, nh) != (sw, sh):
        src = src.resize((nw, nh), Image.Resampling.LANCZOS)
    left = max(0, (nw - width) // 2)
    top = max(0, (nh - height) // 2)
    # Guard rounding so the crop is exactly width x height.
    if left + width > nw:
        left = max(0, nw - width)
    if top + height > nh:
        top = max(0, nh - height)
    out = src.crop((left, top, left + width, top + height))
    if out.size != (width, height):
        out = out.resize((width, height), Image.Resampling.LANCZOS)
    return out


def encode_jpeg(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=JPEG_QUALITY, optimize=True, subsampling=0)
    data = buf.getvalue()
    if len(data) <= MAX_BODY:
        return data
    # Unlikely at 1200x630; drop quality rather than exceeding the Function URL cap.
    for q in (75, 65, 55):
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=q, optimize=True)
        data = buf.getvalue()
        if len(data) <= MAX_BODY:
            return data
    raise ValueError("jpeg too large")


def get_object(bucket: str, key: str, s3=None) -> bytes | None:
    client = s3 or _client()
    try:
        obj = client.get_object(Bucket=bucket, Key=key)
        return obj["Body"].read()
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        if code in {"404", "NoSuchKey", "NotFound"}:
            return None
        raise


def jpeg_response(data: bytes, status: int = 200) -> dict:
    return {
        "statusCode": status,
        "isBase64Encoded": True,
        "headers": {
            "Content-Type": "image/jpeg",
            "Cache-Control": "public, max-age=31536000, immutable",
        },
        "body": base64.b64encode(data).decode("ascii"),
    }


def error_response(status: int, message: str) -> dict:
    # Do not cache errors for a year (the success Cache-Control is immutable).
    return {
        "statusCode": status,
        "isBase64Encoded": False,
        "headers": {
            "Content-Type": "text/plain; charset=utf-8",
            "Cache-Control": "no-store",
        },
        "body": message,
    }


def render(source: bytes, width: int) -> bytes:
    with Image.open(io.BytesIO(source)) as im:
        im.load()
        framed = fit_crop(im, width, target_height(width))
    return encode_jpeg(apply_branding(framed))


def handler(event, context, *, s3=None, bucket=None):
    event = event or {}
    raw_path = event.get("rawPath") or ""
    if not raw_path:
        raw_path = (
            event.get("requestContext", {})
            .get("http", {})
            .get("path", "")
        )
    qs = event.get("queryStringParameters") or {}
    width = parse_width(qs)
    if width is None:
        return error_response(400, "invalid w")
    key = resolve_source_key(raw_path)
    if key is None:
        return error_response(400, "invalid path")

    bucket = bucket or os.environ.get("BUCKET") or "unread-atlas-site-474665692465"
    data = get_object(bucket, key, s3=s3)
    if data is None and key != FALLBACK_KEY:
        data = get_object(bucket, FALLBACK_KEY, s3=s3)
    if data is None:
        return error_response(404, "not found")
    try:
        jpeg = render(data, width)
    except Exception:
        return error_response(500, "render failed")
    if len(jpeg) > MAX_BODY:
        return error_response(500, "too large")
    return jpeg_response(jpeg)
