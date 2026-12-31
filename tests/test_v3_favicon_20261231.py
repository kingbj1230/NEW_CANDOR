"""v3.2 cd-emblem favicon / app icon replacement (2026-12-31).

The legacy 64x64 brick-C favicon is replaced with the approved v3.2 emblem
(navy #0F2440 tile, white C, #6EA0FF check) in every icon surface:
/favicon.ico (multi-size 16/32/48 PNG-in-ICO), /favicon.svg,
/favicon-32x32.png, /favicon.png (64x64) and /apple-touch-icon.png
(180x180 opaque #0F2440 square, padded emblem).
"""
import os
import struct
import unittest

os.environ.setdefault("FLASK_ENV", "development")
os.environ.setdefault("FLASK_SECRET_KEY", "test-secret")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def png_info(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    width, height = struct.unpack(">II", data[16:24])
    bit_depth, color_type = data[24], data[25]
    return width, height, bit_depth, color_type


class V3FaviconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from services import favicon as fav

        cls.fav = fav
        cls.layout = read("templates", "layout.html")
        cls.pages_py = read("routes", "pages.py")

    # --- SVG: exact v3.2 cd-emblem -------------------------------------
    def test_favicon_svg_is_exact_v3_2_emblem(self):
        svg = self.fav.FAVICON_SVG
        self.assertTrue(svg.startswith("<svg xmlns=\"http://www.w3.org/2000/svg\""))
        self.assertIn('viewBox="0 0 32 32"', svg)
        self.assertIn('<rect width="32" height="32" rx="9.5" fill="#0F2440"/>', svg)
        self.assertIn(
            '<path d="M21.3 10.6a8.1 8.1 0 1 0 0 10.8" fill="none" stroke="#FFFFFF" '
            'stroke-width="3.1" stroke-linecap="round"/>',
            svg,
        )
        self.assertIn(
            '<path d="m16.5 17.7 2.9 2.9 5.5-6.3" fill="none" stroke="#6EA0FF" '
            'stroke-width="2.9" stroke-linecap="round" stroke-linejoin="round"/>',
            svg,
        )
        self.assertTrue(svg.rstrip().endswith("</svg>"))

    # --- ICO: 16/32/48 PNG-in-ICO --------------------------------------
    def test_favicon_ico_has_three_png_entries(self):
        data = self.fav.FAVICON_ICO
        reserved, kind, count = struct.unpack("<HHH", data[:6])
        self.assertEqual((reserved, kind, count), (0, 1, 3))
        sizes = []
        for i in range(count):
            entry = data[6 + 16 * i: 6 + 16 * (i + 1)]
            w, h, _colors, _res, _planes, bit_count, size, offset = struct.unpack(
                "<BBBBHHII", entry
            )
            self.assertEqual(bit_count, 32)
            payload = data[offset: offset + size]
            self.assertEqual(payload[:8], b"\x89PNG\r\n\x1a\n")
            pw, ph = struct.unpack(">II", payload[16:24])
            self.assertEqual((pw, ph), (w, h))
            sizes.append(w)
        self.assertEqual(sizes, [16, 32, 48])

    # --- PNG assets -----------------------------------------------------
    def test_favicon_png_assets_dimensions(self):
        self.assertEqual(png_info(self.fav.FAVICON_PNG_32), (32, 32, 8, 6))
        self.assertEqual(png_info(self.fav.FAVICON_PNG), (64, 64, 8, 6))

    def test_apple_touch_icon_is_180_opaque_rgb(self):
        w, h, depth, color_type = png_info(self.fav.APPLE_TOUCH_ICON_PNG)
        self.assertEqual((w, h, depth, color_type), (180, 180, 8, 2))

    # --- Wiring: routes + links ----------------------------------------
    def test_routes_and_links_wired(self):
        for path in (
            '@app.get("/favicon.ico")',
            '@app.get("/favicon.png")',
            '@app.get("/favicon.svg")',
            '@app.get("/favicon-32x32.png")',
            '@app.get("/apple-touch-icon.png")',
        ):
            self.assertIn(path, self.pages_py)
        for html in [self.layout] + [
            read("static", "pages", f"{name}.html")
            for name in ("about", "contact", "privacy", "terms")
        ]:
            self.assertIn('rel="icon" href="/favicon.ico"', html)
            self.assertIn('type="image/svg+xml" href="/favicon.svg"', html)
            self.assertIn('href="/favicon-32x32.png" sizes="32x32"', html)
            self.assertIn('rel="apple-touch-icon" href="/apple-touch-icon.png"', html)

    # --- Live Flask responses ------------------------------------------
    def test_icon_routes_serve_exact_bytes(self):
        import app as app_module

        client = app_module.app.test_client()
        cases = [
            ("/favicon.ico", "image/x-icon", self.fav.FAVICON_ICO),
            ("/favicon.png", "image/png", self.fav.FAVICON_PNG),
            ("/favicon.svg", "image/svg+xml", self.fav.FAVICON_SVG.encode("utf-8")),
            ("/favicon-32x32.png", "image/png", self.fav.FAVICON_PNG_32),
            ("/apple-touch-icon.png", "image/png", self.fav.APPLE_TOUCH_ICON_PNG),
        ]
        for path, mimetype, expected in cases:
            resp = client.get(path)
            self.assertEqual(resp.status_code, 200, path)
            self.assertTrue(resp.headers.get("Content-Type", "").startswith(mimetype), path)
            self.assertEqual(resp.data, expected, path)


if __name__ == "__main__":
    unittest.main()
