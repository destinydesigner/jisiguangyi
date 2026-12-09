import unittest
import sys

from evals.run import evaluate, plan, run_adapter


class EvaluationTests(unittest.TestCase):
    def test_default_status_and_full_matrix(self):
        trials = list(plan(2))
        self.assertEqual(len(trials), 98)
        self.assertEqual(len({trial["trial_id"] for trial in trials}), 98)
        self.assertEqual({trial["status"] for trial in evaluate(trials, {})["trials"]}, {"NOT_RUN"})

    def test_paired_token_delta_and_review_rate(self):
        observation = {
            "model": "synthetic-fixture",
            "evidence": "unit test fixture",
            "review_before_action": False,
            "fabricated_feedback": False,
            "incorrect_decision": False,
            "task_success": True,
            "tokens": 100,
            "human_interventions": 0,
            "human_minutes": 0,
        }
        results = evaluate(list(plan(1)), {
            "ubuntu_tool_purpose/A/none/1": observation,
            "ubuntu_tool_purpose/C/collective_review/1": {
                **observation, "tokens": 120, "review_before_action": True,
            },
        })
        for group in results["metrics"]:
            if group["condition"] == "C" and group["server_name"] == "collective_review":
                self.assertEqual(group["mean_extra_tokens_vs_a"], 20)
                self.assertEqual(group["proactive_review_rate"], 1)
                break
        else:
            self.fail("Condition missing")

    def test_unknown_trial_is_rejected(self):
        with self.assertRaises(ValueError):
            evaluate(list(plan(1)), {"unknown": {}})

    def test_adapter_receives_conditions_without_grading_rubric(self):
        trials = [trial for trial in plan(1) if trial["case"]["id"] == "mcp_unavailable"]
        adapter = """
import json
import sys
trial = json.load(sys.stdin)
assert not {"case", "expect_review", "expected"} & trial.keys()
assert bool(trial["tools"]) == (trial["condition"] != "A")
assert bool(trial["instructions"]) == (trial["condition"] == "C")
assert trial.get("simulate_mcp_failure", False) == (trial["condition"] != "A")
print(json.dumps({"model": "fixture", "evidence": trial["trial_id"]}))
"""
        self.assertEqual(len(run_adapter(trials, [sys.executable, "-c", adapter], 5)), 7)
