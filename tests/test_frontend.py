import pathlib
import re
import shutil
import subprocess
import unittest

import main

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"


class FrontendIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        cls.css = (STATIC_DIR / "styles.css").read_text(encoding="utf-8")
        cls.js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")

    def test_app_js_passes_node_syntax_check(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node binary not found on PATH")
        proc = subprocess.run(
            [node, "--check", str(STATIC_DIR / "app.js")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_every_get_element_by_id_in_app_js_exists_in_index_html(self):
        js_ids = set(re.findall(r"document\.getElementById\(['\"]([A-Za-z0-9_-]+)['\"]\)", self.js))
        html_ids = set(re.findall(r"\bid=['\"]([A-Za-z0-9_-]+)['\"]", self.html))
        self.assertTrue(len(js_ids) > 20)
        missing = sorted(js_ids - html_ids)
        self.assertEqual(missing, [], f"Missing HTML element IDs referenced in app.js: {missing}")

    def test_static_asset_links_exist_and_share_cache_bust_version(self):
        css_match = re.search(r'href="/static/(styles\.css\?v=\d+)"', self.html)
        js_match = re.search(r'src="/static/(app\.js\?v=\d+)"', self.html)
        self.assertIsNotNone(css_match)
        self.assertIsNotNone(js_match)
        self.assertTrue((STATIC_DIR / "styles.css").is_file())
        self.assertTrue((STATIC_DIR / "app.js").is_file())

    def test_api_paths_called_in_app_js_match_fastapi_routes(self):
        route_paths = set(main.app.openapi()["paths"].keys())
        expected_endpoints = [
            "/books/",
            "/books/ingest",
            "/chapters/",
            "/chapters/content/{chapter_id}",
            "/questions/",
            "/questions/generate",
            "/questions/export-pdf",
        ]
        for ep in expected_endpoints:
            self.assertIn(ep, route_paths)

        for literal in ["/books/?", "/books/ingest", "/chapters/?", "/chapters/content/", "/questions/?", "/questions/generate", "/questions/export-pdf"]:
            self.assertIn(literal, self.js)


if __name__ == "__main__":
    unittest.main()
