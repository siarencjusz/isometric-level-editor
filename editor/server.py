#!/usr/bin/env python3
"""Isometric level editor: tiny local server (Python stdlib only).

Serves the editor UI, the asset library and reads/writes level JSON files.

    python editor/server.py --assets path/to/assets --levels path/to/levels

Point --assets/--levels straight into your Ren'Py project's game/ folder
so saved levels land where the game loads them.
"""
import argparse
import json
import mimetypes
import re
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
MANIFEST = "assets.json"


def dump_level(level: dict) -> str:
    """Serialize a level so git diffs stay readable: one map row per line."""

    def j(value):
        return json.dumps(value, ensure_ascii=False)

    items = []
    for key, val in level.items():
        if key == "layers":
            layers = []
            for name, rows in val.items():
                body = ",\n".join(f"      {j(r)}" for r in rows)
                layers.append(f"    {j(name)}: [\n{body}\n    ]")
            items.append('  "layers": {\n' + ",\n".join(layers) + "\n  }")
        elif key == "legend" and val:
            body = ",\n".join(f"    {j(k)}: {j(v)}" for k, v in val.items())
            items.append('  "legend": {\n' + body + "\n  }")
        elif key == "entities" and val:
            body = ",\n".join(f"    {j(e)}" for e in val)
            items.append('  "entities": [\n' + body + "\n  ]")
        else:
            items.append(f"  {j(key)}: {j(val)}")
    return "{\n" + ",\n".join(items) + "\n}\n"


def validate_level(data) -> None:
    if not isinstance(data, dict):
        raise ValueError("level must be an object")
    for key in ("format", "name", "size", "legend", "layers"):
        if key not in data:
            raise ValueError(f"missing key: {key}")
    w, h = data["size"]
    for name, rows in data["layers"].items():
        if len(rows) != h or any(len(r) != w for r in rows):
            raise ValueError(f"layer {name!r} does not match size {w}x{h}")


def safe_join(base: Path, rel: str) -> Path | None:
    target = (base / urllib.parse.unquote(rel)).resolve()
    return target if target.is_relative_to(base.resolve()) and target.is_file() else None


class Handler(BaseHTTPRequestHandler):
    assets_dir: Path
    levels_dir: Path

    def log_message(self, fmt, *args):  # quieter console
        if not self.path.startswith(("/static/", "/assets/")):
            super().log_message(fmt, *args)

    # -- helpers ---------------------------------------------------------
    def send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, obj, status: int = 200) -> None:
        self.send(status, json.dumps(obj).encode(), "application/json")

    def send_error_json(self, status: int, msg: str) -> None:
        self.send_json({"error": msg}, status)

    def send_file(self, path: Path | None) -> None:
        if path is None:
            return self.send_error_json(404, "not found")
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send(200, path.read_bytes(), ctype)

    def level_path(self, path: str) -> Path | None:
        m = re.fullmatch(r"/api/levels/([^/]+)", path)
        if m and NAME_RE.match(m.group(1)):
            return self.levels_dir / f"{m.group(1)}.json"
        return None

    # -- routes ----------------------------------------------------------
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            return self.send_file(STATIC / "index.html")
        if path.startswith("/static/"):
            return self.send_file(safe_join(STATIC, path[len("/static/"):]))
        if path.startswith("/assets/"):
            return self.send_file(safe_join(self.assets_dir, path[len("/assets/"):]))
        if path == "/api/project":
            try:
                manifest = json.loads((self.assets_dir / MANIFEST).read_text("utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                return self.send_error_json(500, f"cannot read {MANIFEST}: {e}")
            levels = sorted(p.stem for p in self.levels_dir.glob("*.json"))
            return self.send_json({"manifest": manifest, "levels": levels})
        lp = self.level_path(path)
        if lp is not None:
            return self.send_file(lp if lp.is_file() else None)
        self.send_error_json(404, "not found")

    def do_PUT(self):
        lp = self.level_path(urllib.parse.urlparse(self.path).path)
        if lp is None:
            return self.send_error_json(400, "bad level name (use letters, digits, _ and -)")
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            validate_level(data)
        except (ValueError, TypeError) as e:
            return self.send_error_json(400, f"invalid level: {e}")
        self.levels_dir.mkdir(parents=True, exist_ok=True)
        lp.write_text(dump_level(data), "utf-8")
        self.send_json({"saved": lp.name})


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--assets", type=Path, default=ROOT.parent / "example" / "assets",
                    help=f"folder with {MANIFEST} and the PNGs it references")
    ap.add_argument("--levels", type=Path, default=ROOT.parent / "example" / "levels",
                    help="folder where level .json files are read and written")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--open", action="store_true", help="open the editor in a browser")
    args = ap.parse_args(argv)

    if not (args.assets / MANIFEST).is_file():
        sys.exit(f"error: {args.assets / MANIFEST} not found")
    Handler.assets_dir = args.assets.resolve()
    Handler.levels_dir = args.levels.resolve()

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"assets: {Handler.assets_dir}\nlevels: {Handler.levels_dir}\neditor: {url}", flush=True)
    if args.open:
        # In a thread: on some systems (WSL, xdg-open) the launcher blocks.
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
