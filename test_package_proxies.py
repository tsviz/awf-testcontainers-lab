import importlib.util
import os
import shutil
import subprocess
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer


spec = importlib.util.spec_from_file_location("package_proxies", "scripts/package-proxies.py")
proxies = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proxies)


class PackageProxyTests(unittest.TestCase):
    @unittest.skipUnless(all(shutil.which(tool) for tool in ("go", "npm", "node")),
                         "Go and Node/npm are required for real package-client coverage")
    def test_real_clients_with_empty_caches(self):
        routes = {}
        origin = ThreadingHTTPServer(("127.0.0.1", 0), proxies.handler(routes, credential="synthetic"))
        upstream = (f"http://127.0.0.1:{origin.server_port}", "synthetic")
        go_proxy = ThreadingHTTPServer(("127.0.0.1", 0), proxies.handler(routes, upstream=upstream, prefix="/go"))
        npm_proxy = ThreadingHTTPServer(("127.0.0.1", 0), proxies.handler(routes, upstream=upstream, prefix="/npm"))
        npm_origin = f"http://127.0.0.1:{npm_proxy.server_port}"
        routes.update(proxies.fixtures(npm_origin))
        servers = [origin, go_proxy, npm_proxy]
        threads = [threading.Thread(target=server.serve_forever) for server in servers]
        for thread in threads:
            thread.start()
        try:
            outcome = subprocess.run(
                ["bash", "scripts/package-consumers.sh"], capture_output=True, text=True, timeout=120,
                env={**os.environ, "GO_FIXTURE_PROXY": f"http://127.0.0.1:{go_proxy.server_port}",
                     "NPM_FIXTURE_PROXY": npm_origin},
            )
            self.assertEqual(outcome.returncode, 0, outcome.stdout + outcome.stderr)
            for package in ("go", "npm"):
                self.assertIn(f"RESULT package_{package}=fresh-download-pass", outcome.stdout)
        finally:
            for server in servers:
                server.shutdown()
                server.server_close()
            for thread in threads:
                thread.join()

    def test_authenticated_upstream_and_bounded_proxy(self):
        routes = proxies.fixtures("http://host.docker.internal:3001")
        origin = ThreadingHTTPServer(("127.0.0.1", 0), proxies.handler(routes, credential="synthetic"))
        proxy = ThreadingHTTPServer(("127.0.0.1", 0), proxies.handler(
            routes, upstream=(f"http://127.0.0.1:{origin.server_port}", "synthetic"), prefix="/go"))
        servers = [origin, proxy]
        threads = [threading.Thread(target=server.serve_forever) for server in servers]
        for thread in threads:
            thread.start()
        try:
            with self.assertRaises(urllib.error.HTTPError) as denied:
                urllib.request.urlopen(f"http://127.0.0.1:{origin.server_port}/go/lab.invalid/private/message/@v/v1.0.0.mod")
            self.assertEqual(denied.exception.code, 401)
            with urllib.request.urlopen(f"http://127.0.0.1:{proxy.server_port}/lab.invalid/private/message/@v/v1.0.0.mod") as response:
                self.assertEqual(response.read(), routes["/go/lab.invalid/private/message/@v/v1.0.0.mod"])
            for route in ("/other", "/../npm/awf-private-message", "/lab.invalid/private/message/@v/v1.0.0.mod?token=x"):
                with self.assertRaises(urllib.error.HTTPError) as denied:
                    urllib.request.urlopen(f"http://127.0.0.1:{proxy.server_port}" + route)
                self.assertEqual(denied.exception.code, 404)
        finally:
            for server in servers:
                server.shutdown()
                server.server_close()
            for thread in threads:
                thread.join()


if __name__ == "__main__":
    unittest.main()