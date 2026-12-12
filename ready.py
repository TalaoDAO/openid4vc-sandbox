#!/usr/bin/env python3
"""Serve the standalone mdoc reader on localhost (Python standard library only)."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import webbrowser


class LocalHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="Open the default browser")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent / "tools" / "mdoc-web-verifier"
    handler = partial(LocalHandler, directory=str(root))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    except OSError as error:
        parser.exit(1, f"Cannot start local reader: {error}\nTry another --port.\n")
    with server:
        url = f"http://localhost:{server.server_port}/"
        print(f"mdoc reader: {url}", flush=True)
        print("Open in Chrome or Edge with Bluetooth enabled. Ctrl+C to stop.", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nReader stopped.")


if __name__ == "__main__":
    main()
