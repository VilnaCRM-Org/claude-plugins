"""Fixture probe: serves the request metrics with a controllable error ratio."""

import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

SERVICE = os.environ.get("SERVICE", "analysis-probe")
ENV = os.environ.get("ENV", "local")
RATIO = float(os.environ.get("ERROR_RATIO", "0"))
TRAFFIC = os.environ.get("TRAFFIC", "on") == "on"
STEP = 0.1
counts = {"200": 0, "500": 0}
seconds = 0.0
lock = threading.Lock()


def tick():
    """Count ten requests a second, the 500 share being RATIO, when traffic is on."""
    global seconds
    while True:
        time.sleep(STEP)
        if not TRAFFIC:
            continue
        with lock:
            counts["500"] += RATIO
            counts["200"] += 1 - RATIO
            seconds += 0.01


def render():
    labels = f'service="{SERVICE}",env="{ENV}"'
    lines = ["# TYPE http_server_requests_total counter"]
    if TRAFFIC:
        for status, value in counts.items():
            lines.append(
                f'http_server_requests_total{{{labels},status="{status}"}} {value}'
            )
        total = counts["200"] + counts["500"]
        lines += [
            "# TYPE http_server_request_duration_seconds histogram",
            (
                "http_server_request_duration_seconds_bucket"
                f'{{{labels},le="+Inf"}} {total}'
            ),
            f"http_server_request_duration_seconds_sum{{{labels}}} {seconds}",
            f"http_server_request_duration_seconds_count{{{labels}}} {total}",
        ]
    return "\n".join(lines) + "\n"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        with lock:
            body = render().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


threading.Thread(target=tick, daemon=True).start()
HTTPServer(("", 8080), Handler).serve_forever()
