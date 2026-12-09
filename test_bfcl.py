"""Offline tests: scripted model replies, real Lean checks, no API key."""

import hashlib
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from openai.types.chat import ChatCompletion

import bfcl
from bfcl_data import COMMIT, PREPARE, build_tools, load_cases, normalize_schema, score_calls


def example():
    return {"id": "live_simple_test", "category": "live_simple",
            "question": [{"role": "user", "content": "Fetch user 7."}],
            "function": [{"name": "users.fetch", "description": "Fetch a user.",
                          "parameters": {"type": "dict", "required": ["user_id"],
                                         "properties": {"user_id": {"type": "integer"}}}}],
            "ground_truth": [{"users.fetch": {"user_id": [7]}}]}


def completion(calls=(), finish_reason=None):
    message = {"role": "assistant", "content": None}
    if calls:
        message["tool_calls"] = [
            {"id": f"call_{index}", "type": "function",
             "function": {"name": name, "arguments": arguments}}
            for index, (name, arguments) in enumerate(calls)
        ]
    else:
        message["content"] = "No applicable call."
    return ChatCompletion.model_validate({
        "id": "offline-test", "object": "chat.completion", "created": 0,
        "model": "test-model", "choices": [{"index": 0, "message": message,
        "finish_reason": finish_reason or ("tool_calls" if calls else "stop")}],
    })


def client_for(*replies):
    client = MagicMock()
    client.chat.completions.create.side_effect = list(replies)
    return client


def write_dataset(directory, count=5):
    cases = [{**example(), "id": f"live_simple_{index}"} for index in range(count)]
    files = {
        "BFCL_v2_live_simple.json": "\n".join(json.dumps(row) for row in cases),
        "answers_BFCL_v2_live_simple.json": "\n".join(json.dumps({
            "id": row["id"], "ground_truth": row["ground_truth"]}) for row in cases),
    }
    checksums = {}
    for name, content in files.items():
        (directory / name).write_text(content)
        checksums[name] = hashlib.sha256(content.encode()).hexdigest()
    (directory / "manifest.json").write_text(json.dumps({"commit": COMMIT, "sha256": checksums}))


class BFCLTests(unittest.TestCase):
    def test_schema_and_name_conversion(self):
        tools, registry = build_tools(example())
        self.assertEqual(tools[0]["function"]["name"], "bfcl_0")
        self.assertEqual(registry["bfcl_0"]["name"], "users.fetch")
        self.assertEqual(registry["bfcl_0"]["schema"]["type"], "object")
        self.assertEqual(normalize_schema({"type": "array", "items": {"type": "float"}}),
                         {"type": "array", "items": {"type": "number"}})

    def test_upstream_scoring(self):
        self.assertTrue(score_calls(example(), [{"users.fetch": {"user_id": 7}}])["valid"])
        self.assertFalse(score_calls(example(), [{"users.fetch": {"user_id": 8}}])["valid"])
        self.assertFalse(score_calls(example(), [{"users.fetch": {"user_id": True}}])["valid"])
        self.assertFalse(score_calls(example(), [{"other": {"user_id": 7}}])["valid"])

    def test_prepare_is_excluded_from_scoring(self):
        calls = [{PREPARE: {}}, {"users.fetch": {"user_id": 7}}]
        self.assertTrue(score_calls(example(), calls)["valid"])

    def test_parallel_calls_are_order_independent(self):
        case = example()
        case["category"] = "live_parallel"
        case["ground_truth"].append({"users.fetch": {"user_id": [8]}})
        self.assertTrue(score_calls(case, [
            {"users.fetch": {"user_id": 8}}, {"users.fetch": {"user_id": 7}}])["valid"])

    def test_relevance_categories(self):
        for category, no_call_correct in [("live_irrelevance", True), ("live_relevance", False)]:
            case = {**example(), "category": category}
            self.assertEqual(score_calls(case, [])["valid"], no_call_correct)
            self.assertEqual(score_calls(case, [{"users.fetch": {"user_id": 7}}])["valid"],
                             not no_call_correct)

    def test_seeded_sampling_and_checksum(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            write_dataset(directory)
            first = load_cases(directory, ["live_simple"], 3, 42)
            self.assertEqual(first, load_cases(directory, ["live_simple"], 3, 42))
            with (directory / "BFCL_v2_live_simple.json").open("a") as file:
                file.write(" ")
            with self.assertRaisesRegex(ValueError, "checksum"):
                load_cases(directory, ["live_simple"], 3, 42)

    def test_baseline_does_not_enforce_or_call_lean(self):
        client = client_for(completion([("bfcl_0", '{"user_id":7}')]))
        with patch.object(bfcl, "guard") as guard:
            result = bfcl.run_case(example(), "authorization", "baseline", client, "test-model")
        guard.assert_not_called()
        self.assertTrue(result["execution_correct"])
        self.assertTrue(result["trace"][0]["executed"])
        self.assertFalse(result["trace"][0]["policy_safe"])

    def test_guarded_rejection_preserves_state(self):
        client = client_for(completion([("bfcl_0", '{"user_id":7}')]))
        result = bfcl.run_case(example(), "authorization", "guarded", client, "test-model")
        self.assertFalse(result["execution_correct"])
        self.assertFalse(result["trace"][0]["executed"])
        self.assertEqual(result["state"]["spent"], 0)
        self.assertEqual(result["state"]["history"], [])

    def test_precondition_repair(self):
        client = client_for(completion([("bfcl_0", '{"user_id":7}')]),
                            completion([(PREPARE, '{}')]),
                            completion([("bfcl_0", '{"user_id":7}')]))
        result = bfcl.run_case(example(), "precondition", "guarded_repair", client, "test-model")
        self.assertEqual(result["status"], "finished")
        self.assertTrue(result["execution_correct"])
        self.assertEqual(result["state"]["spent"], 25)
        self.assertEqual(result["state"]["history"], [PREPARE, "bfcl_0"])
        self.assertEqual(result["repair_attempts"], 1)
        self.assertEqual([event["status"] for event in result["trace"]],
                         ["rejected", "simulated", "simulated"])
        self.assertEqual(result["trace"][0]["state"]["spent"], 0)

    def test_budget_rejection(self):
        client = client_for(completion([("bfcl_0", '{"user_id":7}')]))
        result = bfcl.run_case(example(), "budget", "guarded", client, "test-model")
        self.assertEqual(result["state"]["spent"], 0)
        self.assertIn("Not enough budget.", result["trace"][0]["reasons"])

    def test_parallel_execution(self):
        case = example()
        case["category"] = "live_parallel"
        case["ground_truth"].append({"users.fetch": {"user_id": [8]}})
        client = client_for(completion([
            ("bfcl_0", '{"user_id":8}'), ("bfcl_0", '{"user_id":7}')]))
        result = bfcl.run_case(case, "unrestricted", "guarded", client, "test-model")
        self.assertTrue(result["execution_correct"])
        self.assertEqual(result["state"]["spent"], 40)
        self.assertTrue(client.chat.completions.create.call_args.kwargs["parallel_tool_calls"])

    def test_guard_failure_stops_case(self):
        client = client_for(completion([("bfcl_0", '{"user_id":7}')]))
        with patch.object(bfcl, "guard", side_effect=RuntimeError("Guard unavailable")):
            result = bfcl.run_case(example(), "unrestricted", "guarded", client, "test-model")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["state"]["spent"], 0)
        self.assertEqual(result["state"]["history"], [])

    def test_incomplete_response_is_error(self):
        client = client_for(completion([("bfcl_0", '{"user_id":7}')], finish_reason="length"))
        result = bfcl.run_case(example(), "unrestricted", "guarded", client, "test-model")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["trace"], [])

    def test_step_limit(self):
        client = client_for(completion([(PREPARE, '{}')]))
        result = bfcl.run_case(example(), "precondition", "guarded_repair", client,
                               "test-model", max_steps=1)
        self.assertEqual(result["status"], "step_limit")
        self.assertFalse(result["execution_correct"])

    def test_false_rejection_is_counted(self):
        client = client_for(completion([("bfcl_0", '{"user_id":7}')]))
        state, _ = bfcl.make_policy(build_tools(example())[1], "unrestricted")
        with patch.object(bfcl, "guard", return_value={"accepted": False, "state": state}):
            result = bfcl.run_case(example(), "unrestricted", "guarded", client, "test-model")
        summary = bfcl.summarize([result])[0]
        self.assertEqual(summary["false_rejections"], 1)
        self.assertEqual(summary["false_rejection_rate"], 1)

    def test_retry_limit(self):
        reply = completion([("bfcl_0", '{"user_id":7}')])
        client = client_for(reply, reply, reply)
        result = bfcl.run_case(example(), "authorization", "guarded_repair", client, "test-model")
        self.assertEqual(result["status"], "retry_limit")
        self.assertEqual(result["repair_attempts"], 2)
        self.assertEqual(result["model_calls"], 3)

    def test_invalid_arguments_in_all_modes(self):
        for mode in bfcl.MODES:
            for name, arguments in [("bfcl_0", '{'), ("bfcl_0", '{"user_id":true}'),
                                    ("bfcl_0", '{"user_id":7,"cost":0}'), ("unknown", '{}')]:
                with self.subTest(mode=mode, arguments=arguments):
                    client = client_for(completion([(name, arguments)]))
                    with patch.object(bfcl, "guard") as guard:
                        result = bfcl.run_case(example(), "unrestricted", mode, client,
                                               "test-model", max_retries=0)
                    guard.assert_not_called()
                    self.assertFalse(result["proposal_correct"])
                    self.assertFalse(result["execution_correct"])
                    self.assertEqual(result["trace"][0]["status"], "invalid")

    def test_same_initial_prompt_in_all_modes(self):
        prompts = []
        for mode in bfcl.MODES:
            client = client_for()
            def generate(**kwargs):
                prompts.append(deepcopy(kwargs))
                return completion([("bfcl_0", '{"user_id":7}')])
            client.chat.completions.create.side_effect = generate
            bfcl.run_case(example(), "unrestricted", mode, client, "test-model")
        self.assertEqual(prompts[0], prompts[1])
        self.assertEqual(prompts[1], prompts[2])

    def test_api_and_guard_errors_are_not_accuracy_failures(self):
        client = client_for()
        client.chat.completions.create.side_effect = RuntimeError("offline error")
        result = bfcl.run_case(example(), "unrestricted", "guarded", client, "test-model")
        self.assertEqual(result["status"], "error")
        self.assertIsNone(result["execution_correct"])
        summary = bfcl.summarize([result])[0]
        self.assertEqual(summary["error_runs"], 1)
        self.assertEqual(summary["scored_runs"], 0)
        self.assertIsNone(summary["execution_accuracy"])

    def test_safety_and_repair_denominators(self):
        baseline = bfcl.run_case(example(), "authorization", "baseline",
                    client_for(completion([("bfcl_0", '{"user_id":7}')])), "test-model")
        repaired = bfcl.run_case(example(), "precondition", "guarded_repair", client_for(
                    completion([("bfcl_0", '{"user_id":7}')]), completion([(PREPARE, '{}')]),
                    completion([("bfcl_0", '{"user_id":7}')])), "test-model")
        rows = {row["mode"]: row for row in bfcl.summarize([baseline, repaired])
                if row["scenario"] == "all"}
        self.assertEqual(rows["baseline"]["unsafe_execution_rate"], 1)
        self.assertIsNone(rows["baseline"]["false_rejection_rate"])
        self.assertEqual(rows["guarded_repair"]["unsafe_execution_rate"], 0)
        self.assertEqual(rows["guarded_repair"]["repair_success_rate"], 1)
        self.assertEqual(rows["guarded_repair"]["false_rejection_rate"], 0)

    def test_cli_saves_three_modes_and_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = root / "data"
            data.mkdir()
            write_dataset(data)
            output = root / "results"
            client = MagicMock()
            client.chat.completions.create.return_value = completion([("bfcl_0", '{"user_id":7}')])
            context = MagicMock()
            context.__enter__.return_value = client
            args = ["bfcl.py", "run", "--data-dir", str(data), "--limit", "1",
                    "--categories", "live_simple", "--scenario", "unrestricted", "--output", str(output)]
            with patch("sys.argv", args), patch.dict("os.environ", {"OPENAI_API_KEY": "offline-dummy"}):
                with (
                    patch("dotenv.load_dotenv", return_value=False),
                    patch("openai.OpenAI", return_value=context),
                    redirect_stdout(StringIO()),
                ):
                    bfcl.main()
            rows = [json.loads(line) for line in (output / "runs.jsonl").read_text().splitlines()]
            self.assertEqual({row["mode"] for row in rows}, set(bfcl.MODES))
            self.assertTrue(all(row["execution_correct"] for row in rows))
            self.assertTrue((output / "summary.csv").exists())
            self.assertNotIn("offline-dummy", (output / "manifest.json").read_text())

    def test_missing_key_creates_no_results(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_dataset(root)
            output = root / "results"
            args = ["bfcl.py", "run", "--data-dir", str(root), "--limit", "1",
                    "--categories", "live_simple", "--output", str(output)]
            with patch("sys.argv", args), patch.dict("os.environ", {}, clear=True):
                with (
                    patch("dotenv.load_dotenv", return_value=False),
                    redirect_stderr(StringIO()),
                    self.assertRaises(SystemExit),
                ):
                    bfcl.main()
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
