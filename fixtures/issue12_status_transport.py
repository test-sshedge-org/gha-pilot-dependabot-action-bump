# Licensed to the Apache Software Foundation (ASF) under one
# or more contributor license agreements.  See the NOTICE file
# distributed with this work for additional information
# regarding copyright ownership.  The ASF licenses this file
# to you under the Apache License, Version 2.0 (the
# "License"); you may not use this file except in compliance
# with the License.  You may obtain a copy of the License at
#
#   http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.

"""Prove status transport for a single disposable test PR, not policy compliance."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path


REPO = "test-sshedge-org/gha-pilot-dependabot-action-bump"
REPO_ID = 1495107281
HEAD_BRANCH = "pilot/issue12-status-target"
WORKFLOW_REF = f"{REPO}/.github/workflows/issue12-status-transport.yml@refs/heads/main"
CONTEXT = "qcom-actions-pilot/status-transport"
DESCRIPTION = "Transport proof only; policy not evaluated"
SHA = re.compile(r"[0-9a-f]{40}")
POSITIVE_INTEGER = re.compile(r"[1-9][0-9]{0,17}")


def github(resource: str, payload: dict[str, str] | None = None) -> dict:
    """Call only the named test repository, without logging response or token data."""
    method = "POST" if payload is not None else "GET"
    command = ["gh", "api", "--hostname", "github.com", "--method", method, f"repos/{REPO}/{resource}"]
    if payload is not None:
        command.extend(("--input", "-"))
    try:
        result = subprocess.run(
            command, input=json.dumps(payload) if payload is not None else None,
            capture_output=True, text=True, timeout=30,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"GitHub {method} timed out") from exc
    if result.returncode:
        status = re.search(r"HTTP [0-9]{3}", result.stderr)
        raise ValueError(f"GitHub {method} failed ({status[0] if status else 'no HTTP status'})")
    response = json.loads(result.stdout)
    if not isinstance(response, dict):
        raise ValueError(f"GitHub {method} returned an unexpected response")
    return response


def verify_pr(number: int, head: str, base: str | None = None) -> str:
    """Verify the original draft PR and both sides of the comparison."""
    pr = github(f"pulls/{number}")
    if pr.get("number") != number or pr.get("state") != "open" or pr.get("draft") is not True:
        raise ValueError("the designated test PR is not an open draft")
    for side, branch in (("base", "main"), ("head", HEAD_BRANCH)):
        ref = pr.get(side)
        repository = ref.get("repo") if isinstance(ref, dict) else None
        if not isinstance(repository, dict) or repository.get("id") != REPO_ID or ref.get("ref") != branch:
            raise ValueError("the PR is not the designated same-repository canary")
    current_base = pr["base"].get("sha")
    if pr["head"].get("sha") != head:
        raise ValueError("the PR head no longer matches the preview")
    if not isinstance(current_base, str) or not SHA.fullmatch(current_base) or current_base == head:
        raise ValueError("the PR has no verifiable comparison base")
    if base is not None and current_base != base:
        raise ValueError("the PR base no longer matches the preview")
    return current_base


def publish(number: int, head: str, base: str, run_id: str) -> None:
    """Publish at most one transport marker for the exact verified test commit."""
    verify_pr(number, head, base)
    previous = github(f"commits/{head}/status?per_page=100")
    statuses = previous.get("statuses")
    if (
        previous.get("sha") != head
        or not isinstance(statuses, list)
        or len(statuses) != previous.get("total_count")
        or not all(isinstance(item, dict) for item in statuses)
    ):
        raise ValueError("existing status contexts could not be verified")
    marker = {"context": CONTEXT, "description": DESCRIPTION, "state": "success"}
    verify_pr(number, head, base)
    existing = [item for item in statuses if item.get("context") == CONTEXT]
    if existing:
        if len(existing) != 1 or any(existing[0].get(key) != value for key, value in marker.items()):
            raise ValueError("the transport status context is already used by another result")
        print(f"ALREADY_PUBLISHED PR {number} {head}: {DESCRIPTION}")
        return

    marker["target_url"] = f"https://github.com/{REPO}/actions/runs/{run_id}"
    posted = github(f"statuses/{head}", marker)
    if any(posted.get(key) != value for key, value in marker.items()):
        raise ValueError("GitHub did not confirm the requested transport status; inspect the exact head")
    try:
        verify_pr(number, head, base)
    except ValueError as exc:
        raise ValueError(f"status was posted only to {head}; rechecking the PR failed: {exc}") from exc
    print(f"PUBLISHED PR {number} {head}: {DESCRIPTION}")


def run(mode: str, env: dict[str, str]) -> None:
    """Accept only the initial invocation of the reviewed manual test workflow on main."""
    expected = {
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": REPO,
        "GITHUB_REPOSITORY_ID": str(REPO_ID),
        "GITHUB_WORKFLOW_REF": WORKFLOW_REF,
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_RUN_ATTEMPT": "1",
    }
    revision = env.get("GITHUB_WORKFLOW_SHA", "")
    if any(env.get(key) != value for key, value in expected.items()) or (
        not SHA.fullmatch(revision) or revision != env.get("GITHUB_SHA")
    ):
        raise ValueError("expected an original manual run of this exact test workflow on main")
    number, head = env.get("CANARY_PR", ""), env.get("CANARY_HEAD", "")
    if not POSITIVE_INTEGER.fullmatch(number) or not SHA.fullmatch(head):
        raise ValueError("the canary requires a PR number and an exact lowercase head SHA")
    if mode == "preview":
        output = env.get("GITHUB_OUTPUT")
        if not output:
            raise ValueError("the preview requires a GitHub Actions output file")
        base = verify_pr(int(number), head)
        with Path(output).open("a", encoding="utf-8") as file:
            print(f"head={head}\nbase={base}", file=file)
        print(f"PREVIEW PR {number} {head}: {DESCRIPTION}; no status written")
    elif mode == "publish":
        base, run_id = env.get("CANARY_BASE", ""), env.get("GITHUB_RUN_ID", "")
        if not SHA.fullmatch(base) or not POSITIVE_INTEGER.fullmatch(run_id):
            raise ValueError("the writer requires the verified preview base and a workflow run ID")
        publish(int(number), head, base, run_id)
    else:
        raise ValueError("expected preview or publish")


if __name__ == "__main__":
    try:
        run(sys.argv[1] if len(sys.argv) == 2 else "", dict(os.environ))
    except (OSError, ValueError) as error:
        print(f"::error::Status transport not verified: {error}", file=sys.stderr)
        raise SystemExit(2) from error
