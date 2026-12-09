#!/usr/bin/env python3
"""Local tests for the og-image handler. Uses in-memory S3, no AWS calls."""
from __future__ import annotations

import base64
import io
import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lambda_function as lf  # noqa: E402


class FakeS3:
    def __init__(self, objects: dict[str, bytes]):
        self.objects = objects
        self.gets = []

    def get_object(self, Bucket, Key):
        self.gets.append((Bucket, Key))
        if Key not in self.objects:
            error = type("E", (Exception,), {})("NoSuchKey")
            # botocore-shaped error for get_object's ClientError path is not used;
            # we also stub via a ClientError-like object when needed. Direct miss:
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "NoSuchKey", "Message": "missing"}}, "GetObject")
        return {"Body": io.BytesIO(self.objects[Key])}


def jpeg_bytes(size, color=(40, 80, 120)) -> bytes:
    im = Image.new("RGB", size, color)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def png_bytes(size, color=(10, 20, 30)) -> bytes:
    im = Image.new("RGB", size, color)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def load_repo_image(rel: str) -> bytes:
    root = Path(__file__).resolve().parents[3]
    return (root / rel).read_bytes()


class ResolvePathTests(unittest.TestCase):
    def test_media_key(self):
        self.assertEqual(
            lf.resolve_source_key("/og/atlas/media/gilgamesh-illustration/864.jpg"),
            "atlas/media/gilgamesh-illustration/864.jpg",
        )

    def test_default_and_og(self):
        self.assertEqual(lf.resolve_source_key("/og/default.jpg"), "og.jpg")
        self.assertEqual(lf.resolve_source_key("/og/og.jpg"), "og.jpg")
        self.assertEqual(lf.resolve_source_key("/og/og.png"), "og.png")

    def test_rejects_traversal(self):
        cases = [
            "/og/atlas/media/../og.jpg",
            "/og/../og.jpg",
            "/og/atlas/media/foo/../../../etc/passwd",
            "/og/atlas/media/foo/%2e%2e/og.jpg",
            "/og/%2e%2e/%2e%2e/secret",
            "/og/atlas/media/foo/..%2f..%2fog.jpg",
            "/og/atlas//media/foo/864.jpg",
            r"/og/atlas/media/foo\864.jpg",
        ]
        for path in cases:
            self.assertIsNone(lf.resolve_source_key(path), path)

    def test_rejects_unknown_prefix(self):
        for path in ["/og/secret.jpg", "/og/preview/atlas/media/foo/864.jpg",
                     "/og/atlas/../media/foo/864.jpg", "/og/atlas/media/FOO/864.jpg",
                     "/og/atlas/media/foo/864.gif", "/og/atlas/media/foo/12.jpg.jpg"]:
            self.assertIsNone(lf.resolve_source_key(path), path)

    def test_double_encoded_dots(self):
        # %252e%252e unquotes once to %2e%2e, which is still rejected.
        self.assertIsNone(lf.resolve_source_key("/og/%252e%252e/og.jpg"))


class WidthTests(unittest.TestCase):
    def test_default_and_allowlist(self):
        self.assertEqual(lf.parse_width({}), 1200)
        self.assertEqual(lf.parse_width({"v": "abc"}), 1200)
        self.assertEqual(lf.parse_width({"w": "600"}), 600)
        self.assertEqual(lf.parse_width({"w": "1200"}), 1200)
        self.assertIsNone(lf.parse_width({"w": "999"}))
        self.assertIsNone(lf.parse_width({"w": "1200px"}))
        self.assertIsNone(lf.parse_width({"w": "-1200"}))


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.portrait = jpeg_bytes((864, 1152), (180, 80, 40))
        self.wide = jpeg_bytes((1600, 844), (20, 90, 40))
        self.fallback = jpeg_bytes((1200, 675), (30, 30, 80))
        self.s3 = FakeS3({
            "atlas/media/gilgamesh-illustration/864.jpg": self.portrait,
            "atlas/media/ashurnasirpal-sacred-tree/1600.jpg": self.wide,
            "og.jpg": self.fallback,
        })
        self.bucket = "unread-atlas-site-474665692465"

    def call(self, path, qs=None):
        return lf.handler(
            {"rawPath": path, "queryStringParameters": qs},
            None,
            s3=self.s3,
            bucket=self.bucket,
        )

    def decode(self, resp):
        self.assertEqual(resp["statusCode"], 200)
        self.assertTrue(resp["isBase64Encoded"])
        self.assertEqual(resp["headers"]["Content-Type"], "image/jpeg")
        data = base64.b64decode(resp["body"])
        im = Image.open(io.BytesIO(data))
        return data, im

    def test_article_image_1200(self):
        data, im = self.decode(self.call("/og/atlas/media/gilgamesh-illustration/864.jpg", {"v": "test"}))
        self.assertEqual(im.size, (1200, 630))
        self.assertEqual(im.format, "JPEG")
        self.assertLess(len(data), lf.MAX_BODY)
        self.assertEqual(self.s3.gets[-1][1], "atlas/media/gilgamesh-illustration/864.jpg")

    def test_w_600(self):
        data, im = self.decode(self.call("/og/atlas/media/gilgamesh-illustration/864.jpg", {"w": "600"}))
        self.assertEqual(im.size, (600, 315))
        self.assertLess(len(data), lf.MAX_BODY)

    def test_missing_source_falls_back(self):
        resp = self.call("/og/atlas/media/no-such-image/1280.jpg")
        data, im = self.decode(resp)
        self.assertEqual(im.size, (1200, 630))
        keys = [k for _, k in self.s3.gets]
        self.assertIn("atlas/media/no-such-image/1280.jpg", keys)
        self.assertIn("og.jpg", keys)

    def test_default_card(self):
        _, im = self.decode(self.call("/og/default.jpg"))
        self.assertEqual(im.size, (1200, 630))
        self.assertEqual(self.s3.gets[-1][1], "og.jpg")

    def test_bad_w(self):
        resp = self.call("/og/atlas/media/gilgamesh-illustration/864.jpg", {"w": "999"})
        self.assertEqual(resp["statusCode"], 400)
        self.assertIn("no-store", resp["headers"]["Cache-Control"])
        self.assertEqual(self.s3.gets, [])

    def test_traversal(self):
        resp = self.call("/og/atlas/media/foo/../../og.jpg")
        self.assertEqual(resp["statusCode"], 400)
        self.assertEqual(self.s3.gets, [])

    def test_real_repo_images_if_present(self):
        try:
            g = load_repo_image("web/atlas/media/gilgamesh-illustration/864.jpg")
            og = load_repo_image("web/og.jpg")
        except FileNotFoundError:
            self.skipTest("repo images not present")
        s3 = FakeS3({
            "atlas/media/gilgamesh-illustration/864.jpg": g,
            "og.jpg": og,
        })
        resp = lf.handler(
            {"rawPath": "/og/atlas/media/gilgamesh-illustration/864.jpg",
             "queryStringParameters": {"w": "1200"}},
            None, s3=s3, bucket=self.bucket,
        )
        data, im = self.decode.__func__(self, resp) if False else (None, None)
        self.assertEqual(resp["statusCode"], 200)
        jpeg = base64.b64decode(resp["body"])
        im = Image.open(io.BytesIO(jpeg))
        self.assertEqual(im.size, (1200, 630))
        # Also crop the real default card (1200x675 → 1200x630).
        resp2 = lf.handler(
            {"rawPath": "/og/default.jpg", "queryStringParameters": {}},
            None, s3=s3, bucket=self.bucket,
        )
        im2 = Image.open(io.BytesIO(base64.b64decode(resp2["body"])))
        self.assertEqual(im2.size, (1200, 630))


if __name__ == "__main__":
    unittest.main()
