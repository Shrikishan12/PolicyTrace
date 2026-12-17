"""Loopback dashboard. Use python -m src.dashboard from the project root."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Lock
from urllib.parse import urlsplit
import webbrowser

import requests

from src import history
from src.audit import build_report, run_audit
from src.policy.pipeline import normalize_web_url

WEB = Path(__file__).with_name("web")
AUDIT_LOCK = Lock()


def source_snapshot():
    """Track Python changes without scanning datasets or reading user files."""
    root = WEB.parent
    try:
        return {
            path: path.stat().st_mtime_ns
            for pattern in ("*.py", "*/*.py")
            for path in root.glob(pattern)
        }
    except OSError:
        return None


LOADED_SOURCES = source_snapshot()


def source_status():
    current = source_snapshot()
    if current is None or LOADED_SOURCES is None:
        return "unknown"
    return "current" if current == LOADED_SOURCES else "changed"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    @property
    def origin(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def allowed(self):
        return self.headers.get("Host") == urlsplit(self.origin).netloc

    def send_content(self, content, kind="application/json", code=200):
        if kind == "application/json":
            content = json.dumps(content)
        data = content.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if urlsplit(self.path).path == "/history":
            self.send_header("X-PolicyTrace-Sources", source_status())
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        frame = self.path.startswith("/demo/")
        scripts = "'unsafe-inline'" if frame else "'self'"
        ancestors = "'self'" if frame else "'none'"
        self.send_header("Content-Security-Policy", f"default-src 'self'; script-src {scripts}; "
                         f"frame-ancestors {ancestors}; base-uri 'none'; object-src 'none'")
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # A tab can close or refresh while its history request is in flight.
            # The response cannot be retried on this connection.
            self.close_connection = True

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        path = urlsplit(self.path).path
        static = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/style.css": ("style.css", "text/css")}
        if path in static:
            filename, kind = static[path]
            return self.send_content((WEB / filename).read_text(encoding="utf-8-sig"), kind)
        if path == "/history":
            return self.send_content(history.recent())
        if match := re.fullmatch(r"/history/(\d{1,12})", path):
            report = history.read(int(match[1]))
            if report:
                report["report_id"] = int(match[1])
            return self.send_content(report, code=200 if report else 404)
        self.send_error(404)

    def do_POST(self):
        if (not self.allowed() or self.headers.get("Origin") != self.origin
                or self.headers.get_content_type() != "application/json" or self.path not in {"/audit", "/explain"}):
            return self.send_error(403)
        if not AUDIT_LOCK.acquire(blocking=False):
            return self.send_content({"error": "Another audit is running."}, code=409)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise ValueError("Invalid audit request size.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Invalid audit request.")
            if self.path == "/explain":
                # Only explain a server-side record. Never forward text from the browser.
                key = data.get("report_id")
                if set(data) != {"report_id"} or type(key) is not int or not 0 < key < 10**12:
                    raise ValueError("Select a saved report.")
                saved = history.read(key)
                if not saved or saved.get("demo"):
                    raise ValueError("Select a website report.")
                if saved.get("explanation"):
                    return self.send_content(saved["explanation"])
                from src.llm.evidence_summary import explain_report
                explanation = explain_report(saved)
                if explanation["generated"]:
                    history.save_explanation(key, explanation)
                return self.send_content(explanation)
            if "demo" in data or "observations" in data:
                raise ValueError("Only website audits are supported.")
            target = normalize_web_url(data.get("target", ""))
            policy, behavior = run_audit(target, data.get("policy"), data.get("scope", "cookies"))
            report = build_report(target, policy, behavior)
            report["report_id"] = history.save(report)
            self.send_content(report)
        except ValueError as error:
            self.send_content({"error": str(error)}, code=400)
        except Exception as error:
            self.send_content({"error": f"Audit could not finish ({type(error).__name__})."}, code=500)
        finally:
            AUDIT_LOCK.release()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Open the local PolicyTrace dashboard.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args(argv)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        if args.open:
            url = f"http://127.0.0.1:{args.port}/"
            try:
                response = requests.get(url, timeout=2, allow_redirects=False)
                if "<title>PolicyTrace | Privacy audits</title>" in response.text:
                    webbrowser.open(url)
                    return
            except requests.RequestException:
                pass
        parser.error("Port unavailable. Try --port 8766.")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"PolicyTrace is ready at {url}", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
