"""Summarise only fixed, redacted planner diagnostics from a completed Actions job."""

import json
import os
import re
import subprocess
import sys
import time


TRACE = re.compile(
    r"Exploration: tool=(search|read) category="
    r"(identical-repeat|empty-result|already-seen|new-information) "
    r"calls=(\d+) stalled=(\d+) bytes=(\d+) inspected=(\d+)"
)
ANALYSIS = re.compile(
    r"Analysis: (\d+) tracked readable paths; (\d+) inspected; (\d+) repository bytes; "
    r"(\d+) tool calls; (\d+) model calls; (\d+) input and (\d+) output tokens; "
    r"(\d+) microdollars reserved\."
)
FAILURE = re.compile(
    r"issue-planner analysis: (exploration made no progress|tool call budget exhausted|"
    r"model call budget exhausted|repository read byte budget exhausted|"
    r"aggregate input budget exhausted|aggregate output budget exhausted|"
    r"estimated cost budget exhausted|model wall-clock bound reached)"
)
JOB_NAME = "Calibrate Savant exploration on a representative repository"


def render(log, *, issue, run, conclusion):
    lines = [f"## Repository-scale calibration: {conclusion}",
             f"Fixture: https://github.com/r0w4n/central-integration/issues/{issue}",
             f"Run: https://github.com/r0w4n/central-integration/actions/runs/{run}",
             "", "### Per-call trace"]
    traces = [match.group(0) for match in TRACE.finditer(log)]
    lines.extend(f"- {line}" for line in traces)
    if not traces:
        lines.append("- No result-producing exploration calls recorded.")
    analysis = ANALYSIS.search(log)
    if analysis:
        lines.extend(("", "### Measured usage", analysis.group(0)))
    failure = FAILURE.search(log)
    quality = "Calibration quality verified" in log
    lines.extend(("", "### Outcome",
                  "Calibration quality verified" if conclusion == "success" and quality else
                  f"Quality not verified; reason: {failure.group(1)}" if failure else
                  "Quality not verified; inspect the linked run for the failure."))
    return "\n".join(lines) + "\n"


def api(path, *, allow_escape=False):
    command = ["gh", "api", path]
    if allow_escape:
        command.append("--allow-escape-sequences")
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    run = os.environ["GITHUB_RUN_ID"]
    issue = os.environ["FIXTURE_NUMBER"]
    assert repository == "r0w4n/central-integration" and run.isdecimal()
    if not issue.isdecimal():
        raise ValueError("fixture creation did not produce an issue number")
    jobs = json.loads(api(f"repos/{repository}/actions/runs/{run}/jobs?per_page=100"))["jobs"]
    matches = [job for job in jobs if job["name"].endswith(JOB_NAME)]
    if len(matches) != 1 or matches[0]["status"] != "completed":
        raise ValueError("completed calibration job not found")
    job = matches[0]
    # Completed job logs can lag job status briefly. Retry finitely and never
    # print the raw log, which contains event data and possibly credentials.
    for attempt in range(4):
        try:
            log = api(f"repos/{repository}/actions/jobs/{job['id']}/logs", allow_escape=True)
            break
        except subprocess.CalledProcessError:
            if attempt == 3:
                raise
            time.sleep(3)
    report = render(log, issue=issue, run=run, conclusion=job["conclusion"])
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write(report)
    print(report)
    if job["conclusion"] == "success" and "Calibration quality verified" not in report:
        raise ValueError("calibration job passed without quality verification")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        # No raw GitHub API error body: it can contain untrusted event material.
        print(f"calibration report unavailable: {type(error).__name__}", file=sys.stderr)
        sys.exit(1)
