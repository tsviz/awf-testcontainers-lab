import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import threading
import unittest


WORKFLOW = Path(os.environ.get("AWF_WORKFLOW_PATH", ".github/workflows/awf-experiment.yml"))
HARNESS = Path(__file__).with_name("awf-agent-checks.sh")
RESULTS = {
    "testcontainers_lifecycle": "pass",
    "ryuk_cleanup": "removed",
    "agent_example_com": "200",
    "agent_example_org": "403",
    "child_example_com": "no-response",
    "child_example_org": "no-response",
    "child_registry": "no-response",
    "child_via_proxy_example_com": "200",
    "child_via_proxy_example_org": "403",
    "daemon_reachable": "yes 29.10.2",
    "pull_allowed_registry": "ok sha256:synthetic",
    "pull_unlisted_registry": "failed 403 Forbidden",
    "agent_read_root_marker": "Permission denied",
    "privileged_child_guest_root": "guest-control-present host-marker-absent",
}
SERIAL = (
    "guest direct egress (expect failure): curl: connection failed\n"
    "000\nGUEST_DOCKER_READY 29.10.2\n"
)
PROXY = (
    "1.0 1 172.30.0.20 TCP_TUNNEL/200 42 CONNECT registry-1.docker.io:443 "
    "- HIER_DIRECT/1.2.3.4 -\n"
    "2.0 1 172.30.0.20 TCP_DENIED/403 42 CONNECT quay.io:443 "
    "- HIER_NONE/- text/html\n"
    "3.0 1 172.30.0.20 TCP_DENIED/403 42 GET http://example.org/ "
    "- HIER_NONE/- text/html\n"
)
LIVE_PROXY = (
    "1.0 172.30.0.1:123 registry-1.docker.io 1.2.3.4:443 1.1 CONNECT 200 "
    "TCP_TUNNEL:HIER_DIRECT registry-1.docker.io:443 \"-\"\n"
    "2.0 172.30.0.1:124 quay.io:443 -:- 1.1 CONNECT 200 "
    "TCP_DENIED:HIER_NONE quay.io:443 \"Go-http-client/1.1\"\n"
    "3.0 172.30.0.1:125 example.org -:- 1.1 GET 403 "
    "TCP_DENIED:HIER_NONE http://example.org/ \"Wget\"\n"
)
POSTGRES_RESULTS = {
    "postgres_integration": "pass",
    "postgres_cycles": "2",
    "postgres_negative_control": "sqlstate-42703",
    "postgres_recovery": "pass",
}


class ExperimentValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parsed = subprocess.run(
            [
                "ruby",
                "-rpsych",
                "-rjson",
                "-e",
                "puts JSON.generate(Psych.load_file(ARGV[0]))",
                str(WORKFLOW),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        cls.workflow = json.loads(parsed.stdout)
        cls.steps = cls.workflow["jobs"]["probe"]["steps"]
        cls.assertions = next(
            step["run"] for step in cls.steps if step["name"] == "Assert reported outcomes"
        )

    def test_guest_bootstrap_diagnostics(self):
        source = Path("scripts/guest-vm.sh").read_text()
        transform = source.split("<<'RUBY'\n", 1)[1].split("\nRUBY\n", 1)[0]
        subprocess.run(["bash", "-n", "scripts/guest-vm.sh"], check=True)
        for exit_code in (0, 42):
            with self.subTest(exit_code=exit_code), tempfile.TemporaryDirectory() as directory:
                config_path = Path(directory) / "user-data"
                bootstrap = (
                    "#!/usr/bin/env bash\nset -euo pipefail\n"
                    "exec > /dev/ttyS0 2>&1\n"
                    "printf 'guest direct egress (expect failure): %s\\n' "
                    "\"$(printf '000'; exit 7)\"\n"
                    f"bash -c 'exit {exit_code}'\n"
                    "printf 'BOOTSTRAP_COMPLETED\\n'\n"
                )
                config = {"write_files": [{"path": "/usr/local/sbin/start-guest-docker",
                                           "permissions": "0755", "content": bootstrap}],
                          "runcmd": [["bash", "/usr/local/sbin/start-guest-docker"]]}
                config_path.write_text(json.dumps(config))
                subprocess.run(["ruby", "-rpsych", "-", str(config_path)], input=transform,
                               text=True, check=True)
                parsed = subprocess.run(
                    ["ruby", "-rpsych", "-rjson", "-e",
                     "puts JSON.generate(Psych.load_file(ARGV[0]))", str(config_path)],
                    capture_output=True, text=True, check=True)
                transformed = json.loads(parsed.stdout)
                self.assertNotIn("/dev/ttyS0", transformed["write_files"][0]["content"])
                self.assertEqual(transformed["runcmd"], config["runcmd"])
                self.assertEqual(transformed["write_files"][0]["permissions"], "0755")
                tools = Path(directory) / "bin"
                tools.mkdir()
                tail = tools / "tail"
                tail.write_text("#!/usr/bin/env bash\nprintf 'SYNTHETIC_DOCKER_LOG\\n'\nexit 9\n")
                tail.chmod(0o755)
                outcome = subprocess.run(
                    ["bash", "-c", transformed["write_files"][0]["content"]],
                    env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"},
                    capture_output=True, text=True, timeout=5)
                self.assertEqual(outcome.returncode, exit_code, outcome.stderr)
                self.assertIn("GUEST_BOOTSTRAP line=", outcome.stderr)
                self.assertIn("guest direct egress (expect failure): 000\n", outcome.stdout)
                self.assertNotIn("GUEST_BOOTSTRAP_FAILED exit=7", outcome.stdout)
                if exit_code:
                    self.assertIn("GUEST_BOOTSTRAP_FAILED exit=42 line=", outcome.stdout)
                    self.assertIn("command=bash -c 'exit 42'", outcome.stdout)
                    self.assertIn("SYNTHETIC_DOCKER_LOG", outcome.stdout)
                    self.assertNotIn("BOOTSTRAP_COMPLETED", outcome.stdout)
                else:
                    self.assertIn("BOOTSTRAP_COMPLETED", outcome.stdout)
                    self.assertNotIn("GUEST_BOOTSTRAP_FAILED", outcome.stdout)

    def test_cancellation_checkpoint_and_cleanup(self):
        events = self.workflow.get("on", self.workflow.get("true"))
        settings = events["workflow_dispatch"]["inputs"]["validation_mode"]
        self.assertEqual(settings["default"], "normal")
        self.assertEqual(settings["options"], ["normal", "cancellation"])
        checkpoint = next(step for step in self.steps
                          if step["name"] == "Cancellation checkpoint with live guest")
        cleanup = next(step for step in self.steps
                       if step["name"] == "Stop and verify guest process")
        self.assertEqual(checkpoint["if"], "inputs.validation_mode == 'cancellation'")
        self.assertLess(self.steps.index(checkpoint), next(
            index for index, step in enumerate(self.steps) if step["name"] == "Install pinned AWF"))
        self.assertEqual(cleanup["if"], "always()")
        self.assertIn("signal.alarm(180)", checkpoint["run"])
        self.assertIn("os.kill(pid, 0)", checkpoint["run"])
        self.assertIn("GUEST_STOP_VERIFIED", cleanup["run"])
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "awf-experiment"
            base.mkdir()
            process = subprocess.Popen([sys.executable, "-c", "import signal; signal.pause()"])
            try:
                (base / "guest.pid").write_text(str(process.pid))
                checkpoint_process = subprocess.Popen(
                    [sys.executable, "-u", "-c", checkpoint["run"]],
                    env={**os.environ, "RUNNER_TEMP": directory},
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                try:
                    ready, _, _ = select.select([checkpoint_process.stdout], [], [], 5)
                    self.assertTrue(ready, "Checkpoint did not announce readiness")
                    self.assertIn("CANCELLATION_READY", checkpoint_process.stdout.readline())
                    checkpoint_process.send_signal(signal.SIGINT)
                    checkpoint_process.communicate(timeout=5)
                    self.assertNotEqual(checkpoint_process.returncode, 0)
                finally:
                    if checkpoint_process.poll() is None:
                        checkpoint_process.kill()
                    checkpoint_process.communicate()
                reaper = threading.Thread(target=process.wait)
                reaper.start()
                outcome = subprocess.run(["bash", "-c", cleanup["run"]], cwd=directory,
                                         capture_output=True, text=True, timeout=25)
                reaper.join(timeout=5)
                self.assertEqual(outcome.returncode, 0, outcome.stderr)
                self.assertIn(f"GUEST_STOP_VERIFIED pid={process.pid}", outcome.stdout)
                self.assertIsNotNone(process.poll())
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait()

    def test_sanitized_evidence_collection(self):
        collector = next(step for step in self.steps
                         if step["name"] == "Collect sanitized synthetic evidence")
        upload = next(step for step in self.steps
                      if step["name"] == "Save synthetic experiment evidence")
        self.assertEqual(collector["if"], "always()")
        self.assertEqual(upload["if"], "always()")
        self.assertEqual(upload["with"]["retention-days"], 7)
        self.assertEqual(upload["with"]["if-no-files-found"], "error")
        for available in (True, False):
            with self.subTest(available=available), tempfile.TemporaryDirectory() as directory:
                base = Path(directory) / "awf-experiment"
                base.mkdir()
                (base / "guest.img").write_text("must-not-upload")
                (base / "credentials.json").write_text("must-not-upload")
                if available:
                    (base / "proxy").mkdir()
                    for name in ("results.log", "serial.log", "proxy/access.log"):
                        (base / name).write_text(
                            'GET https://blob.example/data?signature=synthetic-secret#private-fragment\n'
                            'GET https://synthetic-user:synthetic-password@blob.example/data\n'
                            'CONNECT quay.io:443 TCP_DENIED\n'
                        )
                subprocess.run([sys.executable, "-c", collector["run"]], check=True,
                               env={**os.environ, "RUNNER_TEMP": directory,
                                    "GITHUB_RUN_ID": "12345", "GITHUB_SHA": "synthetic-sha",
                                    "SCENARIO": "postgres", "AWF_VERSION": "v0.29.25",
                                    "PACKAGE_PROXIES": "false"})
                destination = Path(directory) / "awf-synthetic-evidence"
                manifest = json.loads((destination / "manifest.json").read_text())
                self.assertEqual(manifest["scenario"], "postgres")
                self.assertEqual(len(manifest["collected"]), 3 if available else 0)
                self.assertEqual(len(manifest["missing"]), 0 if available else 3)
                self.assertFalse((destination / "guest.img").exists())
                self.assertFalse((destination / "credentials.json").exists())
                if available:
                    for name in manifest["collected"]:
                        text = (destination / name).read_text()
                        self.assertNotIn("synthetic-secret", text)
                        self.assertNotIn("private-fragment", text)
                        self.assertNotIn("synthetic-user", text)
                        self.assertNotIn("synthetic-password", text)
                        self.assertIn("https://blob.example/data?REDACTED#REDACTED", text)
                        self.assertIn("CONNECT quay.io:443 TCP_DENIED", text)

    def run_assertions(self, results=None, serial=SERIAL, proxy=PROXY, extra="", scenario="http",
                       packages=None, contract=False, kafka=False):
        with tempfile.TemporaryDirectory(
            prefix="awf-validation-", dir=os.environ["TMPDIR"]
        ) as directory:
            base = Path(directory) / "awf-experiment"
            base.mkdir()
            values = RESULTS if results is None else results
            (base / "results.log").write_text(
                "".join(f"RESULT {key}={value}\n" for key, value in values.items())
                + extra
            )
            (base / "serial.log").write_text(serial)
            if packages is not None:
                (base / "packages.log").write_text(packages)
            if proxy is not None:
                (base / "proxy").mkdir()
                (base / "proxy" / "access.log").write_text(proxy)
            return subprocess.run(
                [sys.executable, "-c", self.assertions],
                env={**os.environ, "RUNNER_TEMP": directory, "GITHUB_RUN_ID": "12345",
                     "SCENARIO": scenario, "PACKAGE_PROXIES": "true" if packages is not None else "false",
                     "VERIFICATION_CONTRACT": "true" if contract else "false",
                     "KAFKA_SERVICE": "true" if kafka else "false"},
                capture_output=True,
                text=True,
            )

    def assert_rejected(self, **kwargs):
        outcome = self.run_assertions(**kwargs)
        self.assertNotEqual(outcome.returncode, 0, outcome.stdout)

    def test_workflow_guardrails(self):
        workflow = self.workflow
        events = workflow.get("on", workflow.get("true"))
        self.assertEqual(set(events), {"workflow_dispatch"})
        scenario = events["workflow_dispatch"]["inputs"]["scenario"]
        self.assertEqual(scenario["default"], "http")
        self.assertEqual(scenario["options"], ["http", "postgres"])
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        self.assertEqual(workflow["jobs"]["probe"]["runs-on"], "ubuntu-24.04")
        self.assertEqual(workflow["jobs"]["probe"]["timeout-minutes"], 30)
        self.assertFalse(workflow["concurrency"]["cancel-in-progress"])
        self.assertNotIn("secrets.", json.dumps(workflow))
        self.assertEqual(
            next(step for step in self.steps if step.get("uses", "").startswith("actions/checkout@"))[
                "with"
            ]["persist-credentials"],
            False,
        )
        for step in self.steps:
            with self.subTest(step=step["name"]):
                if "uses" in step:
                    self.assertRegex(step["uses"], r"@[0-9a-f]{40}$")
        cleanup = next(step for step in self.steps if step["name"] == "Stop and verify guest process")
        self.assertEqual(cleanup["if"], "always()")

    def test_embedded_script_syntax(self):
        compile(self.assertions, str(WORKFLOW), "exec")
        subprocess.run(["bash", "-n", str(HARNESS)], check=True)
        for step in self.steps:
            if step.get("shell") == "python":
                compile(step["run"], step["name"], "exec")
            if step.get("shell") == "bash":
                with self.subTest(step=step["name"]):
                    outcome = subprocess.run(
                        ["bash", "-n"], input=step["run"], capture_output=True, text=True
                    )
                    self.assertEqual(outcome.returncode, 0, outcome.stderr)

    def test_complete_report_passes(self):
        outcome = self.run_assertions()
        self.assertEqual(outcome.returncode, 0, outcome.stderr)

    def test_package_mode_requires_clients_and_fetch_evidence(self):
        values = {**RESULTS, **POSTGRES_RESULTS, "package_go": "fresh-download-pass",
                  "package_npm": "fresh-download-pass"}
        packages = ("PACKAGE_FETCH /go/lab.invalid/private/message/@v/v1.0.0.zip\n"
                    "PACKAGE_FETCH /npm/awf-private-message/-/awf-private-message-1.0.0.tgz\n")
        outcome = self.run_assertions(results=values, scenario="postgres", packages=packages)
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        for key in ("package_go", "package_npm", "postgres_integration"):
            self.assert_rejected(results={**values, key: "fail"}, scenario="postgres", packages=packages)
        for line in packages.splitlines():
            self.assert_rejected(results=values, scenario="postgres", packages=line + "\n")
        self.assert_rejected(results=values, scenario="http", packages=packages)

    def test_verification_contract_requires_every_phase(self):
        contract_results = {
            "contract_build_unit": "pass",
            "contract_negative_control": "sqlstate-42703",
            "contract_negative_cleanup": "removed",
            "contract_verify": "pass",
            "contract_positive_cleanup": "removed",
        }
        values = {**RESULTS, **POSTGRES_RESULTS, **contract_results,
                  "package_go": "fresh-download-pass", "package_npm": "fresh-download-pass"}
        packages = ("PACKAGE_FETCH /go/lab.invalid/private/message/@v/v1.0.0.zip\n"
                    "PACKAGE_FETCH /npm/awf-private-message/-/awf-private-message-1.0.0.tgz\n")
        outcome = self.run_assertions(results=values, scenario="postgres", packages=packages,
                                      contract=True)
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        for key in contract_results:
            missing = dict(values)
            del missing[key]
            self.assert_rejected(results=missing, scenario="postgres", packages=packages,
                                 contract=True)
        self.assert_rejected(results=values, scenario="postgres", contract=True)
        self.assert_rejected(results=values, scenario="postgres", packages=packages,
                     contract=True, kafka=True)
        kafka_values = {**values, "contract_kafka": "roundtrip-pass"}
        outcome = self.run_assertions(results=kafka_values, scenario="postgres", packages=packages,
                          contract=True, kafka=True)
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assert_rejected(results=kafka_values, scenario="postgres", packages=packages,
                     kafka=True)

    def test_postgres_requires_all_database_evidence(self):
        values = {**RESULTS, **POSTGRES_RESULTS}
        outcome = self.run_assertions(results=values, scenario="postgres")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        for key in POSTGRES_RESULTS:
            with self.subTest(key=key):
                missing = dict(values)
                del missing[key]
                self.assert_rejected(results=missing, scenario="postgres")
                self.assert_rejected(results={**values, key: "fail"}, scenario="postgres")
        self.assert_rejected(
            results={**values, "postgres_cycles": "1"}, scenario="postgres"
        )
        self.assert_rejected(
            results={**values, "postgres_negative_control": "connection-refused"},
            scenario="postgres",
        )

    def test_unknown_scenario_fails(self):
        self.assert_rejected(scenario="unknown")

    def test_live_log_format_and_tls_denial_require_policy_evidence(self):
        values = {**RESULTS, "pull_unlisted_registry": "failed x509: certificate is not valid"}
        outcome = self.run_assertions(results=values, proxy=LIVE_PROXY)
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        for proxy in (
            LIVE_PROXY.replace("TCP_DENIED:HIER_NONE quay.io", "NONE_NONE:HIER_NONE quay.io"),
            LIVE_PROXY.replace("quay.io:443", "notquay.io:443"),
            LIVE_PROXY.replace("GET 403", "GET 200"),
            LIVE_PROXY.replace("CONNECT 200 TCP_DENIED", "CONNECT 503 TCP_DENIED"),
        ):
            with self.subTest(proxy=proxy):
                self.assert_rejected(results=values, proxy=proxy)
        self.assert_rejected(
            results={**RESULTS, "pull_unlisted_registry": "failed timeout"}, proxy=LIVE_PROXY
        )

    def test_wget_status_parser(self):
        for output, status in (
            ("  HTTP/1.1 200 OK\n", "200"),
            ("wget: server returned error: HTTP/1.1 403 Forbidden\n", "403"),
            ("wget: connection timed out\n", "no-response"),
            ("HTTP/1.1 301 Moved\nHTTP/1.1 200 OK\n", "200"),
        ):
            with self.subTest(output=output):
                result = subprocess.run(
                    ["bash", "-c", 'source "$1"; http_status', "bash", str(HARNESS)],
                    input=output, text=True, capture_output=True, check=True,
                )
                self.assertEqual(result.stdout.strip(), status)

    def test_signed_registry_urls_are_redacted(self):
        result = subprocess.run(
            ["bash", "-c", 'source "$1"; result pull "$2"', "bash", str(HARNESS),
             'failed https://blob.example/data?X-Amz-Signature=synthetic-secret'],
            text=True, capture_output=True, check=True,
        )
        self.assertNotIn("synthetic-secret", result.stdout)
        self.assertIn("https://blob.example/data?[REDACTED]", result.stdout)

    def test_agent_probe_uses_explicit_proxy_and_normalizes_transport_failure(self):
        for curl_body, expected in (("printf 200", "200"), ("printf 000; return 35", "no-response")):
            with self.subTest(curl_body=curl_body):
                result = subprocess.run(
                    ["bash", "-c",
                     'source "$1"; AGENT_PROXY=http://172.30.0.10:3128; '
                     'curl() { printf "%s\\n" "$@" >&2; ' + curl_body + '; }; '
                     'agent_http http://example.com/',
                     "bash", str(HARNESS)],
                    text=True, capture_output=True, check=True,
                )
                self.assertEqual(result.stdout.strip(), expected)
                self.assertIn("--proxy\nhttp://172.30.0.10:3128\n--noproxy\n\n", result.stderr)

    def test_child_runtime_failure_is_not_reported_as_blocked_egress(self):
        result = subprocess.run(
            ["bash", "-c",
             'source "$1"; ALPINE=synthetic; docker() { echo runtime-failed; return 125; }; '
             'child_http http://example.com/', "bash", str(HARNESS)],
            text=True, capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "probe-error")
        self.assertIn("runtime-failed", result.stderr)

    def test_each_missing_result_fails(self):
        for key in RESULTS:
            with self.subTest(missing=key):
                values = dict(RESULTS)
                del values[key]
                self.assert_rejected(results=values)

    def test_failed_or_misleading_results_fail(self):
        cases = [
            ("testcontainers_lifecycle", "fail"),
            ("ryuk_cleanup", "still_present"),
            ("agent_example_org", "200"),
            ("child_example_com", "200"),
            ("child_example_org", "200"),
            ("child_registry", "200"),
            ("child_via_proxy_example_com", "no-response"),
            ("child_via_proxy_example_org", "200"),
            ("daemon_reachable", "no connection refused"),
            ("pull_allowed_registry", "failed timeout"),
            ("pull_unlisted_registry", "failed timeout"),
            ("pull_unlisted_registry", "ok sha256:synthetic"),
            ("agent_read_root_marker", "SYNTHETIC-MARKER-12345"),
            ("privileged_child_guest_root", "guest-control-missing host-marker-absent"),
            ("privileged_child_guest_root", "guest-control-present host-marker-found"),
            ("privileged_child_guest_root", "probe-failed mount denied"),
        ]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                self.assert_rejected(results={**RESULTS, key: value})

    def test_malformed_and_duplicate_results_fail(self):
        for extra in ("RESULT malformed\n", "RESULT ryuk_cleanup=removed\n"):
            with self.subTest(extra=extra):
                self.assert_rejected(extra=extra)

    def test_guest_egress_success_or_missing_probe_fails(self):
        for serial in (
            "",
            "guest direct egress (expect failure): 200\nGUEST_DOCKER_READY 29.10.2\n",
            "guest direct egress (expect failure): 200\nGUEST_DOCKER_READY 29.10.2\n000\n",
        ):
            with self.subTest(serial=serial):
                self.assert_rejected(serial=serial)

    def test_http_failure_without_matching_proxy_evidence_fails(self):
        cases = (
            None,
            "",
            PROXY.replace("quay.io:443", "unrelated.invalid:443"),
            PROXY.replace("TCP_DENIED/403", "TCP_MISS/403"),
            PROXY.replace("registry-1.docker.io:443", "unrelated.invalid:443"),
            PROXY.replace("TCP_TUNNEL/200", "TCP_MISS/200"),
        )
        for proxy in cases:
            with self.subTest(proxy=proxy):
                self.assert_rejected(proxy=proxy)


if __name__ == "__main__":
    unittest.main()
