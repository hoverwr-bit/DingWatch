#!/usr/bin/env python3
"""End-to-end regression tests for MCP cold-start, WebUI CSP/syntax, and macOS Vision OCR."""

from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestGlobalE2E(unittest.TestCase):
    def test_stdio_mcp_cold_start_note_search_and_curate(self) -> None:
        """Fresh data dir connected via stdio MCP must auto-create default Inbox and index immediately."""
        with tempfile.TemporaryDirectory(prefix="dw-mcp-cold-") as tmp:
            data_dir = Path(tmp) / "fresh_data"
            reqs = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "ping"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "dingwatch_add_note",
                        "arguments": {
                            "title": "Cold Start Spec",
                            "content_text": "Apple Silicon local SQLite FTS5 indexing",
                            "tags": ["e2e"],
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "dingwatch_search", "arguments": {"query": "Silicon"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {"name": "dingwatch_overview", "arguments": {}},
                },
            ]
            stdin_payload = "\n".join(json.dumps(r) for r in reqs) + "\n"
            proc = subprocess.run(
                [sys.executable, "-m", "dingwatch.cli", "--data-dir", str(data_dir), "mcp"],
                cwd=str(ROOT),
                input=stdin_payload,
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(proc.stderr.strip(), "", msg=f"Unexpected stderr: {proc.stderr}")

            responses = {r["id"]: r for r in (json.loads(line) for line in proc.stdout.splitlines() if line.strip())}
            self.assertEqual(len(responses), 6)  # notification produced no response
            self.assertEqual(responses[2]["result"], {})
            tool_names = [t["name"] for t in responses[3]["result"]["tools"]]
            self.assertIn("dingwatch_search", tool_names)
            self.assertIn("dingwatch_add_note", tool_names)

            add_res = responses[4]["result"]
            self.assertFalse(add_res["isError"], msg=add_res)
            search_res = json.loads(responses[5]["result"]["content"][0]["text"])
            self.assertEqual(search_res["total_count"], 1)
            self.assertEqual(search_res["items"][0]["title"], "Cold Start Spec")

            ov_res = json.loads(responses[6]["result"]["content"][0]["text"])
            self.assertGreaterEqual(ov_res["collections"], 1)
            self.assertEqual(ov_res["items"], 1)

    def test_global_webui_csp_no_inline_styles_and_valid_js(self) -> None:
        """Ensure global WebUI complies with strict style-src 'self' CSP and parses cleanly."""
        web_dir = ROOT / "web-global" if (ROOT / "web-global").is_dir() else ROOT / "web"
        html = (web_dir / "index.html").read_text(encoding="utf-8")
        inline_styles = re.findall(r"\sstyle\s*=", html, flags=re.IGNORECASE)
        self.assertEqual(inline_styles, [], f"Inline style attributes violate strict CSP in {web_dir / 'index.html'}")
        if shutil.which("node"):
            proc = subprocess.run(["node", "--check", str(web_dir / "app.js")], capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    @unittest.skipUnless(platform.system() == "Darwin" and shutil.which("swiftc"), "macOS Vision OCR test")
    def test_macos_vision_ocr_helper_fast_and_bounded_fallback(self) -> None:
        """Compile ocr_helper.swift cleanly and verify offline OCR extracts text without hanging."""
        ocr_src = ROOT / "macos" / "ocr_helper.swift"
        if not ocr_src.is_file():
            self.skipTest("ocr_helper.swift not present")
        with tempfile.TemporaryDirectory(prefix="dw-e2e-ocr-") as tmp:
            ocr_bin = Path(tmp) / "dingwatch-ocr"
            comp = subprocess.run(
                [
                    "swiftc",
                    "-O",
                    "-framework",
                    "Vision",
                    "-framework",
                    "ImageIO",
                    "-framework",
                    "PDFKit",
                    "-framework",
                    "Cocoa",
                    str(ocr_src),
                    "-o",
                    str(ocr_bin),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(comp.returncode, 0, msg=comp.stderr)
            self.assertEqual(comp.stderr.strip(), "", msg=f"Swift warnings in ocr_helper.swift:\n{comp.stderr}")

            # Generate a crisp synthetic text PNG via CoreGraphics/CoreText
            png_path = Path(tmp) / "ocr_fixture.png"
            gen_src = Path(tmp) / "gen_png.swift"
            gen_bin = Path(tmp) / "gen_png"
            gen_src.write_text(
                """
import Foundation
import CoreGraphics
import CoreText
import ImageIO
import UniformTypeIdentifiers

let w = 720, h = 180
let cs = CGColorSpaceCreateDeviceRGB()
let ctx = CGContext(
    data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
    space: cs, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
)!
ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
let attr = CFAttributedStringCreate(nil, "DingWatch Vision 2026" as CFString, [
    kCTFontAttributeName: CTFontCreateWithName("Helvetica-Bold" as CFString, 44, nil),
    kCTForegroundColorAttributeName: CGColor(red: 0, green: 0, blue: 0, alpha: 1),
] as CFDictionary)!
ctx.textPosition = CGPoint(x: 24, y: 68)
CTLineDraw(CTLineCreateWithAttributedString(attr), ctx)
let cg = ctx.makeImage()!
let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL, UTType.png.identifier as CFString, 1, nil)!
CGImageDestinationAddImage(dest, cg, nil)
CGImageDestinationFinalize(dest)
""",
                encoding="utf-8",
            )
            subprocess.run(
                ["swiftc", "-O", "-framework", "CoreGraphics", "-framework", "CoreText", "-framework", "ImageIO", "-framework", "UniformTypeIdentifiers", str(gen_src), "-o", str(gen_bin)],
                check=True,
                capture_output=True,
                timeout=60,
            )
            subprocess.run([str(gen_bin), str(png_path)], check=True, timeout=10)

            # Fast mode must finish quickly (<5s)
            fast_res = subprocess.run([str(ocr_bin), "--fast", str(png_path)], capture_output=True, text=True, timeout=10)
            self.assertEqual(fast_res.returncode, 0, msg=fast_res.stderr)
            self.assertIn("2026", fast_res.stdout)

            # Default mode (accurate with 5s bounded fallback) must never hang 30s
            def_res = subprocess.run([str(ocr_bin), str(png_path)], capture_output=True, text=True, timeout=12)
            self.assertEqual(def_res.returncode, 0, msg=def_res.stderr)
            self.assertIn("2026", def_res.stdout)


if __name__ == "__main__":
    unittest.main()
