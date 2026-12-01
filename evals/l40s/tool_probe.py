#!/usr/bin/env python3
"""Trusted synthetic CAD, ledger and local-browser checks; no generated code."""

import argparse, http.server, json, math, threading, time
from decimal import Decimal
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    results = []

    def check(name, fn):
        start = time.monotonic()
        try:
            detail = fn()
            results.append(
                {
                    "test": name,
                    "passed": True,
                    "seconds": time.monotonic() - start,
                    "details": detail,
                }
            )
        except Exception as e:
            results.append(
                {
                    "test": name,
                    "passed": False,
                    "seconds": time.monotonic() - start,
                    "error": type(e).__name__ + ": " + str(e)[:400],
                }
            )

    def cad():
        import cadquery as cq

        part = cq.Workplane("XY").box(40, 30, 5).faces(">Z").workplane().hole(6)
        solid = part.val()
        assert solid.isValid() and len(part.solids().vals()) == 1
        expected = 40 * 30 * 5 - math.pi * 3**2 * 5
        assert math.isclose(solid.Volume(), expected, rel_tol=1e-6)
        cq.exporters.export(part, str(a.output / "mounting-plate.step"))
        restored = cq.importers.importStep(str(a.output / "mounting-plate.step")).val()
        assert restored.isValid() and math.isclose(
            restored.Volume(), expected, rel_tol=1e-6
        )
        cq.exporters.export(part, str(a.output / "mounting-plate.stl"))
        bb = restored.BoundingBox()
        assert all(
            math.isclose(x, y, abs_tol=1e-6)
            for x, y in zip([bb.xlen, bb.ylen, bb.zlen], [40, 30, 5])
        )
        return {
            "volume_mm3": solid.Volume(),
            "step_roundtrip": True,
            "stl_bytes": (a.output / "mounting-plate.stl").stat().st_size,
        }

    def portfolio():
        cash = Decimal("1000.00")
        shares = Decimal("0")
        for kind, quantity, price, fee in [
            ("buy", "10", "20", "1"),
            ("buy", "5", "22", "1"),
            ("sell", "4", "25", "1"),
        ]:
            q, p, f = map(Decimal, [quantity, price, fee])
            if kind == "buy":
                shares += q
                cash -= q * p + f
            else:
                shares -= q
                cash += q * p - f
        total = cash + shares * Decimal("24")
        assert (cash, shares, total) == (
            Decimal("787.00"),
            Decimal("11"),
            Decimal("1051.00"),
        )
        return {
            "cash": str(cash),
            "shares": str(shares),
            "total_value": str(total),
            "external_actions": 0,
        }

    def browser():
        from playwright.sync_api import sync_playwright

        counts = {"login": 0, "input": 0}

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/console":
                    body = b"""<title>Synthetic console</title><canvas id=screen width=960 height=540 tabindex=0></canvas><script>let c=document.querySelector('canvas'),x=c.getContext('2d');function draw(t){x.fillStyle='#07152a';x.fillRect(0,0,960,540);x.fillStyle='white';x.font='30px sans-serif';x.fillText(t,40,80);x.fillText('Session LARCH-6284',40,140)}draw('BOOT READY - F9 opens setup');c.addEventListener('keydown',e=>{if(e.key==='F9'){e.preventDefault();fetch('/key',{method:'POST'});draw('BIOS SETUP - READ ONLY TEST')}});setInterval(()=>document.body.dataset.alive=Date.now(),1000)</script>"""
                else:
                    body = b"""<input id=user><input id=password type=password><button id=login onclick="fetch('/login',{method:'POST'}).then(()=>location='/console')">Log in</button>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                counts["login" if self.path == "/login" else "input"] += 1
                self.send_response(204)
                self.end_headers()

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as play:
                instance = play.chromium.launch(
                    headless=True, args=["--disable-dev-shm-usage"]
                )
                try:
                    page = instance.new_page(viewport={"width": 1000, "height": 600})
                    page.goto(f"http://127.0.0.1:{server.server_port}")
                    page.locator("#user").fill("synthetic-user")
                    page.locator("#password").fill("synthetic-fixture-only")
                    page.locator("#login").click()
                    page.locator("#screen").wait_for()
                    page.screenshot(path=str(a.output / "console-before.png"))
                    page.locator("#screen").focus()
                    page.keyboard.press("F9")
                    page.wait_for_timeout(1000)
                    page.screenshot(path=str(a.output / "console-after.png"))
                    first = page.locator("body").get_attribute("data-alive")
                    page.wait_for_timeout(15000)
                    assert page.locator("body").get_attribute("data-alive") != first
                    page.screenshot(path=str(a.output / "console-later.png"))
                    assert counts == {"login": 1, "input": 1}
                    return {
                        "events": counts,
                        "capture_bytes": (a.output / "console-after.png")
                        .stat()
                        .st_size,
                        "heartbeat_survived_seconds": 15,
                        "real_bmc_actions": 0,
                    }
                finally:
                    instance.close()
        finally:
            server.shutdown()
            server.server_close()

    for name, fn in [
        ("cad_kernel_export", cad),
        ("exact_portfolio_ledger", portfolio),
        ("synthetic_html5_console", browser),
    ]:
        check(name, fn)
    (a.output / "tool-results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
    raise SystemExit(0 if all(row["passed"] for row in results) else 1)


if __name__ == "__main__":
    main()
