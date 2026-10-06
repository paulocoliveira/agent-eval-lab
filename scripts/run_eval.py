"""One ADK eval run, with a nonzero process exit when evaluation fails."""

import asyncio
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
from uuid import uuid4

from google.adk.evaluation.agent_evaluator import AgentEvaluator
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet
from google.adk.evaluation.local_eval_set_results_manager import LocalEvalSetResultsManager

from support_agent.agent import MODEL  # Load the same .env as the agent.

ROOT = Path(__file__).resolve().parents[1]


async def run() -> int:
    if not __debug__:
        raise RuntimeError("Run evaluation without -O: ADK uses assertions for failed evals.")
    output = ROOT / "outputs" / f"eval-{uuid4().hex}"
    output.mkdir(parents=True)
    config = EvalConfig.model_validate_json((ROOT / "evals/test_config.json").read_text())
    eval_set = EvalSet.model_validate_json((ROOT / "evals/healthy.evalset.json").read_text())
    report = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "model": MODEL,
        "google_adk": version("google-adk"),
        "google_genai": version("google-genai"),
        "num_runs": 1,
        "eval_config": config.model_dump(mode="json"),
        "eval_set": eval_set.model_dump(mode="json"),
    }
    try:
        await AgentEvaluator.evaluate_eval_set(
            agent_module="support_agent",
            eval_set=eval_set,
            eval_config=config,
            num_runs=1,
            print_detailed_results=True,
            output_file=str(output / "metrics.csv"),
            app_name="support_agent",
            eval_set_results_manager=LocalEvalSetResultsManager(agents_dir=str(output)),
        )
        report["status"] = "passed"
    except Exception as exc:
        report.update(status="failed_or_blocked", error_type=type(exc).__name__, error=str(exc))
        print(f"ADK evaluation did not pass: {exc}")
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    (output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Result: {report['status']}; evidence: {output}")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
