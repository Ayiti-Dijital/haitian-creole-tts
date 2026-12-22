"""Live training dashboard in your browser. No packages needed.

    python3 -m voice.dashboard          shows the newest run
    python3 -m voice.dashboard --demo   makes a PRETEND run first, to try it out

The training writes one line per report into runs/<name>/metrics.jsonl, such as
{"step": 100, "loss": 42.1, "check_loss": 44.0, "time": 1767000000}, the planned
number of steps into runs/<name>/config.json as {"steps": 20000}, and test
sentences into runs/<name>/samples/. This page only reads those files.
"""

import argparse
import json
import math
import random
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

RUNS = Path(__file__).resolve().parent.parent / "runs"
PAGE = Path(__file__).with_name("dashboard.html")


def newest_run(runs: Path) -> Path | None:
    files = sorted(runs.glob("*/metrics.jsonl"), key=lambda file: file.stat().st_mtime)
    return files[-1].parent if files else None


def read_run(runs: Path) -> dict:
    """Everything the page shows about the newest run."""
    run = newest_run(runs)
    if not run:
        return {"name": None, "metrics": [], "samples": [], "steps": None, "running": False, "now": time.time()}
    metrics = []
    for line in (run / "metrics.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            metrics.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # the training is writing this line right now
    config = run / "config.json"
    plan = json.loads(config.read_text(encoding="utf-8")) if config.is_file() else {}
    samples = sorted((file.name for file in run.glob("samples/*.wav")), reverse=True)
    thin = max(1, len(metrics) // 1000)  # the chart needs no more points than that
    return {"name": run.name, "metrics": metrics[:-1:thin] + metrics[-1:], "samples": samples[:20],
            "steps": plan.get("steps"), "running": plan.get("running", True), "now": time.time()}


def make_demo(runs: Path) -> None:
    run = runs / "demo"
    run.mkdir(parents=True, exist_ok=True)
    (run / "config.json").write_text('{"steps": 20000}', encoding="utf-8")
    start = time.time() - 6000
    with (run / "metrics.jsonl").open("w", encoding="utf-8") as file:
        for step in range(100, 12001, 100):
            loss = 20 + 70 * math.exp(-step / 2500)
            row = {"step": step, "loss": loss + random.gauss(0, 1.5),
                   "check_loss": loss + 3 + random.gauss(0, 0.8), "time": start + step / 2}
            file.write(json.dumps(row) + "\n")


def handler(runs: Path) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = unquote(self.path.split("?")[0])
            run = newest_run(runs)
            if path == "/":
                self.reply(PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/data":
                self.reply(json.dumps(read_run(runs)).encode(), "application/json")
            elif run and path.startswith("/samples/"):
                # Only files that are really in the samples folder.
                files = {file.name: file for file in run.glob("samples/*.wav")}
                file = files.get(path.removeprefix("/samples/"))
                self.reply(file.read_bytes(), "audio/wav") if file else self.send_error(404)
            else:
                self.send_error(404)

        def reply(self, body: bytes, kind: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            pass

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Show the training live in the browser.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--demo", action="store_true", help="make a pretend run first")
    args = parser.parse_args()
    if args.demo:
        make_demo(RUNS)
    # 127.0.0.1: only this computer can open the page.
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(RUNS))
    print(f"Open http://localhost:{args.port}  (Ctrl+C stops the dashboard, not the training)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
