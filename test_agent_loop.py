import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("evidence", ROOT / "scripts/agent-evidence.py")
EVIDENCE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EVIDENCE)


def yaml_document(path, frontmatter=False):
    source = path.read_text().split("---", 2)[1] if frontmatter else path.read_text()
    parsed = subprocess.run(
        ["ruby", "-rpsych", "-rjson", "-e", "puts JSON.generate(Psych.load(STDIN.read))"],
        input=source, text=True, capture_output=True, check=True,
    )
    return json.loads(parsed.stdout)


class ContractValidationTests(unittest.TestCase):
    def test_build_and_awf_share_workspace_module_cache(self):
        workflow = yaml_document(ROOT / ".github/workflows/awf-experiment.yml")
        job = workflow["jobs"]["probe"]
        self.assertEqual(job["env"]["GOPATH"], "${{ github.workspace }}/.agent-go")
        self.assertEqual(job["env"]["GOMODCACHE"], "${{ github.workspace }}/.agent-go/pkg/mod")
        self.assertEqual(job["env"]["GOCACHE"], "${{ github.workspace }}/.agent-go-build")
        launch = next(step["run"] for step in job["steps"]
                      if step["name"] == "Run synthetic checks inside AWF")
        for variable in ("GOPATH", "GOMODCACHE", "GOCACHE"):
            self.assertIn(f'--env {variable}="$(go env {variable})"', launch)

    def run_contract(self, *, build_exit=0, negative_exit=1, positive_exit=0,
                     negative_log="CONTRACT_EXPECTED_SQLSTATE_42703\nCONTRACT_TEARDOWN_PASS\n",
                     positive_log="CONTRACT_INTEGRATION_PASS\nCONTRACT_TEARDOWN_PASS\n",
                     docker_exit=0, leaks="", kafka=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tools = root / "bin"
            tools.mkdir()
            make = tools / "make"
            make.write_text(
                "#!/usr/bin/env bash\n"
                f'if [[ "$*" == *agent-build* ]]; then exit {build_exit}; fi\n'
                'if [[ "${CONTRACT_PLANT_FAILURE:-0}" == 1 ]]; then\n'
                f"  printf '%s' {shlex.quote(negative_log)}\n  exit {negative_exit}\nfi\n"
                f"printf '%s' {shlex.quote(positive_log)}\nexit {positive_exit}\n"
            )
            docker = tools / "docker"
            docker.write_text(
                f"#!/usr/bin/env bash\nprintf '%s' {shlex.quote(leaks)}\nexit {docker_exit}\n"
            )
            make.chmod(0o755)
            docker.chmod(0o755)
            return subprocess.run(
                ["bash", str(ROOT / "scripts/verification-contract.sh")], cwd=root,
                 env={**os.environ, "PATH": str(tools) + os.pathsep + os.environ["PATH"],
                     "KAFKA_SERVICE": "true" if kafka else "false"},
                text=True, capture_output=True, timeout=15,
            )

    def test_kafka_requires_roundtrip_in_both_runs(self):
        negative = "CONTRACT_EXPECTED_SQLSTATE_42703\nCONTRACT_TEARDOWN_PASS\n"
        positive = "CONTRACT_INTEGRATION_PASS\nCONTRACT_TEARDOWN_PASS\n"
        marker = "CONTRACT_KAFKA_ROUNDTRIP_PASS\n"
        outcome = self.run_contract(kafka=True, negative_log=negative + marker,
                                    positive_log=positive + marker)
        self.assertEqual(outcome.returncode, 0, outcome.stdout + outcome.stderr)
        self.assertIn("RESULT contract_kafka=roundtrip-pass", outcome.stdout)
        for before, after in ((negative, positive + marker), (negative + marker, positive)):
            self.assertNotEqual(self.run_contract(kafka=True, negative_log=before,
                                                  positive_log=after).returncode, 0)

    def test_exact_failure_recovery_and_both_teardowns_are_required(self):
        result = self.run_contract()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for marker in ("contract_build_unit=pass", "contract_negative_control=sqlstate-42703",
                       "contract_negative_cleanup=removed", "contract_verify=pass",
                       "contract_positive_cleanup=removed"):
            self.assertIn("RESULT " + marker, result.stdout)
        for failure in (
            {"build_exit": 1}, {"negative_exit": 0}, {"positive_exit": 1},
            {"negative_log": "CONTRACT_INFRASTRUCTURE_FAILED\nCONTRACT_TEARDOWN_PASS\n"},
            {"negative_log": "CONTRACT_EXPECTED_SQLSTATE_42703\n"},
            {"negative_log": "CONTRACT_EXPECTED_SQLSTATE_42703\nCONTRACT_TEARDOWN_PASS\nCONTRACT_INTEGRATION_PASS\n"},
            {"positive_log": "CONTRACT_TEARDOWN_PASS\n"},
            {"positive_log": "CONTRACT_INTEGRATION_PASS\n"},
            {"docker_exit": 1}, {"leaks": "leftover-container\n"},
        ):
            with self.subTest(failure=failure):
                outcome = self.run_contract(**failure)
                self.assertNotEqual(outcome.returncode, 0, outcome.stdout)


class AgentWorkflowTests(unittest.TestCase):
    def test_bounded_read_only_workflows(self):
        workflows = [
            yaml_document(ROOT / ".github/workflows/agent-preflight.yml"),
            yaml_document(ROOT / ".github/workflows/copilot-agent-loop.md", True),
        ]
        for index, workflow in enumerate(workflows):
            events = workflow.get("on", workflow.get("true"))
            expected = {"workflow_dispatch", "workflow_call"} if index == 0 else {"workflow_dispatch"}
            self.assertEqual(set(events), expected)
            self.assertEqual(workflow["permissions"], {"contents": "read"})
            self.assertEqual(workflow["concurrency"]["group"], "synthetic-awf-guest-docker")
            self.assertFalse(workflow["concurrency"]["cancel-in-progress"])
            self.assertNotIn("DOCKER_HOST", workflow.get("env", {}))
            self.assertNotIn("secrets.", json.dumps(workflow.get("env", {})))
        agent = workflows[1]
        self.assertEqual(agent["env"]["GUEST_PROFILE"], "agent")
        preflight = workflows[0]["jobs"]["preflight"]
        self.assertEqual(preflight["env"]["GUEST_PROFILE"], "agent")
        for steps in (agent["pre-agent-steps"], preflight["steps"]):
            setup = next(step for step in steps if step.get("uses", "").startswith("actions/setup-go@"))
            self.assertEqual(setup["with"]["go-version"], "1.27.5")
        self.assertEqual(agent["engine"], {"id": "copilot", "bare": True})
        self.assertEqual(agent["sandbox"]["agent"]["version"], "v0.29.25")
        self.assertEqual(
            agent["sandbox"]["agent"]["checksums-sha256"],
            "e8b5d99f400951a9e033b093481084d1492fbe53f2292f3c60618ed1fb492bfe",
        )
        self.assertEqual(
            agent["sandbox"]["agent"]["allow-host-ports"], [12375, *range(40000, 40020)]
        )
        self.assertLessEqual(agent["max-turns"], 20)
        self.assertEqual(agent["max-ai-credits"], 30)
        self.assertIs(agent["safe-outputs"]["noop"]["report-as-issue"], False)
        self.assertIs(agent["safe-outputs"]["threat-detection"]["report-as-issue"], False)
        for key in ("create-issue", "report-missing-tool", "report-missing-data", "report-incomplete", "report-failure-as-issue",
                    "report-failed-jobs", "activation-comments"):
            self.assertIs(agent["safe-outputs"][key], False)
        cleanup = next(s for s in agent["post-steps"] if s["name"].startswith("Stop "))
        self.assertEqual(cleanup["if"], "always()")

    def test_workflow_and_helper_syntax_and_action_pins(self):
        agent = yaml_document(ROOT / ".github/workflows/copilot-agent-loop.md", True)
        preflight = yaml_document(ROOT / ".github/workflows/agent-preflight.yml")
        steps = preflight["jobs"]["preflight"]["steps"]
        steps += agent["pre-steps"] + agent["pre-agent-steps"] + agent["post-steps"]
        for step in steps:
            if "uses" in step:
                self.assertRegex(step["uses"], r"@[0-9a-f]{40}$")
            elif step.get("shell") == "python":
                compile(step["run"], step["name"], "exec")
            else:
                with self.subTest(step=step["name"]):
                    subprocess.run(["bash", "-n"], input=step["run"], text=True, check=True)
        for script in (ROOT / "scripts").glob("*.sh"):
            subprocess.run(["bash", "-n", str(script)], check=True)

    def test_compiled_agent_excludes_real_inference_token(self):
        path = ROOT / ".github/workflows/copilot-agent-loop.lock.yml"
        workflow = yaml_document(path)
        agent = workflow["jobs"]["agent"]
        self.assertEqual(agent["permissions"], {"contents": "read"})
        for name, job in workflow["jobs"].items():
            with self.subTest(job=name):
                self.assertNotIn("write", job.get("permissions", {}).values())
        for job_name in ("agent", "detection"):
            installer = next(
                step["run"] for step in workflow["jobs"][job_name]["steps"]
                if step["name"] == "Install AWF binary"
            )
            self.assertIn(
                "v0.29.25 --checksums-sha256 "
                "e8b5d99f400951a9e033b093481084d1492fbe53f2292f3c60618ed1fb492bfe",
                installer,
            )
        launch = next(
            step["run"] for step in agent["steps"]
            if "--env-all --exclude-env" in step.get("run", "")
        )
        self.assertIn("--exclude-env COPILOT_GITHUB_TOKEN", launch)
        self.assertIn('GH_AW_MAX_AI_CREDITS="30"', launch)
        self.assertIn("--legacy-security --enable-host-access", launch)
        self.assertIn("--allow-host-ports 80,443,8080,12375,40000", launch)
        self.assertNotIn("--env DOCKER_HOST=", launch)

    def test_negative_control_requires_failure_and_exact_assertion(self):
        for status, output, accepted in (
            (1, 'EXPECTED_PAYLOAD_MISMATCH: got "MIXED CASE"; want "Mixed Case"', True),
            (0, 'EXPECTED_PAYLOAD_MISMATCH: got "MIXED CASE"; want "Mixed Case"', False),
            (1, "dial tcp: connection refused", False),
        ):
            with self.subTest(status=status, output=output):
                with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as directory:
                    root = Path(directory)
                    (root / "scripts").mkdir()
                    (root / "scripts/run-agent-test-awf.sh").write_text(
                        f"printf '%s\\n' '{output}'\nexit {status}\n"
                    )
                    result = subprocess.run(
                        ["bash", str(ROOT / "scripts/agent-negative-control.sh")],
                        cwd=root, env={**os.environ, "RUNNER_TEMP": directory},
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode == 0, accepted, result.stdout)


class ImmutableEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"])
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        self.root, self.state, self.output = base / "repo", base / "state", base / "output"
        (self.root / "agent-loop").mkdir(parents=True)
        (self.root / "scripts").mkdir()
        (self.root / EVIDENCE.TARGET).write_text("broken application\n")
        (self.root / "agent-loop/payload_test.go").write_text("original tests\n")
        (self.root / "scripts/guest-vm.sh").write_text("trusted guest helper\n")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        EVIDENCE.snapshot(self.root, self.state)

    def fix(self):
        (self.root / EVIDENCE.TARGET).write_text("fixed application\n")

    def verify(self):
        EVIDENCE.verify(self.root, self.state, self.output)

    def test_only_application_change_stages_original_tests(self):
        self.fix()
        (self.root / "agent-loop/bypass_test.go").write_text("untrusted extra source\n")
        self.verify()
        stage = self.root / ".agent-verified"
        self.assertEqual((stage / "payload_test.go").read_text(), "original tests\n")
        self.assertEqual((stage / "payload.go").read_text(), "fixed application\n")
        self.assertFalse((stage / "bypass_test.go").exists())
        self.assertIn("+fixed application", (self.output / "agent.patch").read_text())

    def test_test_or_host_helper_change_is_rejected(self):
        for path in ("agent-loop/payload_test.go", "scripts/guest-vm.sh"):
            with self.subTest(path=path):
                self.fix()
                original = (self.root / path).read_bytes()
                (self.root / path).write_text("tampered\n")
                with self.assertRaises(SystemExit):
                    self.verify()
                (self.root / path).write_bytes(original)

    def test_unchanged_application_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.verify()

    def test_deleted_immutable_file_is_rejected(self):
        self.fix()
        (self.root / "agent-loop/payload_test.go").unlink()
        with self.assertRaises(SystemExit):
            self.verify()

    def test_symlink_application_is_rejected(self):
        path = self.root / EVIDENCE.TARGET
        path.unlink()
        path.symlink_to(self.root / "agent-loop/payload_test.go")
        with self.assertRaises(SystemExit):
            self.verify()

    def test_preexisting_stage_is_rejected(self):
        self.fix()
        (self.root / ".agent-verified").symlink_to(self.output)
        with self.assertRaises(SystemExit):
            self.verify()


if __name__ == "__main__":
    unittest.main()
