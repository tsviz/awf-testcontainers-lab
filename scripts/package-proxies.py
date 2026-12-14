import argparse
import hashlib
import io
import json
import secrets
import sys
import tarfile
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def fixtures(npm_origin):
    module = "module lab.invalid/private/message\n\ngo 1.25\n"
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        for name, content in {
            "go.mod": module,
            "message.go": 'package message\nfunc Value() string { return "proxy-fixture" }\n',
        }.items():
            bundle.writestr("lab.invalid/private/message@v1.0.0/" + name, content)
    package = io.BytesIO()
    with tarfile.open(fileobj=package, mode="w:gz") as bundle:
        for name, content in {
            "package.json": json.dumps({"name": "awf-private-message", "version": "1.0.0",
                                        "main": "index.js"}),
            "index.js": 'module.exports = "proxy-fixture";\n',
        }.items():
            payload = content.encode()
            member = tarfile.TarInfo("package/" + name)
            member.size = len(payload)
            bundle.addfile(member, io.BytesIO(payload))
    tarball = package.getvalue()
    return {
        "/go/lab.invalid/private/message/@v/v1.0.0.mod": module.encode(),
        "/go/lab.invalid/private/message/@v/v1.0.0.info":
            b'{"Version":"v1.0.0","Time":"2026-01-01T00:00:00Z"}',
        "/go/lab.invalid/private/message/@v/v1.0.0.zip": archive.getvalue(),
        "/npm/awf-private-message/-/awf-private-message-1.0.0.tgz": tarball,
        "/npm/awf-private-message": json.dumps({
            "name": "awf-private-message", "dist-tags": {"latest": "1.0.0"},
            "versions": {"1.0.0": {"name": "awf-private-message", "version": "1.0.0",
                "dist": {"tarball": npm_origin + "/awf-private-message/-/awf-private-message-1.0.0.tgz",
                         "shasum": hashlib.sha1(tarball).hexdigest()}}},
        }).encode(),
    }


def handler(routes, credential=None, upstream=None, prefix="", events=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            route = prefix + self.path
            if credential is not None and not secrets.compare_digest(
                self.headers.get("Authorization", ""), "Bearer " + credential
            ):
                self.send_error(401)
                return
            if route not in routes:
                self.send_error(404)
                return
            if upstream is None:
                payload = routes[route]
            else:
                request = urllib.request.Request(upstream[0] + route,
                                                headers={"Authorization": "Bearer " + upstream[1]})
                try:
                    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                        request, timeout=10
                    ) as response:
                        payload = response.read()
                except urllib.error.URLError:
                    self.send_error(502)
                    return
            self.send_response(200)
            self.send_header("Content-Type", "application/json" if route.endswith("/awf-private-message")
                             else "application/octet-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            if events is not None:
                print("PACKAGE_FETCH " + route, file=events, flush=True)
    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--npm-origin", default="http://host.docker.internal:3001")
    args = parser.parse_args()
    routes = fixtures(args.npm_origin)
    credential = secrets.token_urlsafe(32)
    origin = ThreadingHTTPServer(("127.0.0.1", 0), handler(routes, credential=credential))
    upstream = (f"http://127.0.0.1:{origin.server_port}", credential)
    servers = [origin] + [ThreadingHTTPServer((args.bind, port),
               handler(routes, upstream=upstream, prefix=prefix, events=sys.stdout))
               for port, prefix in ((3000, "/go"), (3001, "/npm"))]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    print("PACKAGE_PROXIES_READY", flush=True)
    try:
        threading.Event().wait()
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()