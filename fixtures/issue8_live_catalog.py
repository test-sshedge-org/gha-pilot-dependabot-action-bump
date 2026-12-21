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
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Check only the fixed synthetic action in an authentic test-org PR run."""

import base64
import json
import os
import re
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPOSITORY = "test-sshedge-org/gha-pilot-dependabot-action-bump"
WORKFLOW = ".github/workflows/dependabot-action-probe.yml"
TEMPLATE = "7aa394a9436da49d690c55bb50ae2acc5f4c36dc"
ACTION = "sshedge71/test-allowlist-action-src2-1796737202"
SHA = re.compile(r"[a-f0-9]{40}")
USE = re.compile(
    rf"^([ \t]*uses:[ \t]*{re.escape(ACTION)}@)([a-f0-9]{{40}})(?:[ \t]+#.*)?[ \t]*$",
    re.MULTILINE,
)
LIMIT = 128 * 1024
CASES = {
    49121083114: (1, "dependabot", "main", "8cfe6701b900b7bfba2d508b6b819fe48b78f7c1"),
    49138638827: (2, "fork", "main", "f6118d7aa1f650a4e711d6f4608f53518091d68a"),
    49139181775: (3, "human", "p10-queue-base", "6eeb8428b56ea9c3bc8bfddb3d221267b7ab0691"),
}


class NoRedirect(HTTPRedirectHandler):
    """Keep the consumer token on the fixed GitHub API origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(path: str, **params: str) -> object:
    url = f"https://api.github.com/repos/{REPOSITORY}/{path}?{urlencode(params)}"
    headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {os.environ['GH_TOKEN']}"}
    with build_opener(NoRedirect()).open(Request(url, headers=headers), timeout=15) as result:
        body = result.read(LIMIT + 1)
    if len(body) > LIMIT:
        raise ValueError("GitHub response exceeds the fixture size limit")
    return json.loads(body)


def workflow_at(sha: str) -> str:
    blob = fetch(f"contents/{WORKFLOW}", ref=sha)
    if not isinstance(blob, dict) or blob.get("type") != "file" or blob.get("encoding") != "base64":
        raise ValueError("fixture workflow is not a text file")
    return base64.b64decode("".join(blob["content"].splitlines()), validate=True).decode()


def fixture_pin(template: str, candidate: str) -> str:
    matches = list(USE.finditer(candidate))
    if len(matches) != 1 or len(list(USE.finditer(template))) != 1:
        raise ValueError("cannot identify one exact synthetic action pin")
    if USE.sub(r"\g<1>PIN", candidate) != USE.sub(r"\g<1>PIN", template):
        raise ValueError("candidate differs from the fixed fixture beyond the action pin")
    return matches[0][2]


def match_pr(event: dict) -> tuple[dict, str]:
    run = event["workflow_run"]
    if (
        event["action"] != "completed" or run["event"] != "pull_request"
        or run["path"] != WORKFLOW or run["repository"]["full_name"] != REPOSITORY
    ):
        raise ValueError("not a completed PR run of the test fixture")
    number, expected_case, base_ref, sha = CASES[run["id"]]
    pr = fetch(f"pulls/{number}")
    if not isinstance(pr, dict):
        raise ValueError("expected pilot PR metadata")
    if (
        pr["state"] != "open" or pr["number"] != number
        or run["head_sha"] != sha or pr["head"]["sha"] != sha
        or pr["head"]["ref"] != run["head_branch"]
        or pr["head"]["repo"]["id"] != run["head_repository"]["id"]
        or pr["base"]["repo"]["full_name"] != REPOSITORY or pr["base"]["ref"] != base_ref
        or not SHA.fullmatch(pr["base"]["sha"])
    ):
        raise ValueError("PR head or base does not match the workflow run")
    if pr["head"]["repo"]["id"] != pr["base"]["repo"]["id"]:
        case = "fork"
    elif pr["user"]["login"] == "dependabot[bot]" and pr["user"]["type"] == "Bot":
        case = "dependabot"
    elif pr["user"]["type"] == "User":
        case = "human"
    else:
        raise ValueError("unsupported pilot PR author")
    if case != expected_case or (case == "dependabot" and run["actor"]["login"] != "dependabot[bot]"):
        raise ValueError("unexpected author or actor provenance")
    return pr, case


def resolve(event_path: Path, candidate_path: Path) -> int:
    event = json.loads(event_path.read_text(encoding="utf-8"))
    pr, case = match_pr(event)
    number, run_id = pr["number"], event["workflow_run"]["id"]
    if type(number) is not int or type(run_id) is not int:
        raise ValueError("invalid PR or run identifier")
    base, head = pr["base"]["sha"], pr["head"]["sha"]
    pin = fixture_pin(workflow_at(TEMPLATE), workflow_at(head))
    candidate_path.write_text(pin, encoding="utf-8")
    print(f"case={case} pr={number} event_run={run_id} base={base} head={head}")
    return 0


def compare(candidate_path: Path, catalog_path: Path) -> int:
    if "GH_TOKEN" in os.environ or "GITHUB_TOKEN" in os.environ:
        raise ValueError("unexpected credential in the comparison step")
    pin = candidate_path.read_text(encoding="utf-8")
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if not SHA.fullmatch(pin) or not isinstance(catalog, dict) or set(catalog) != {ACTION}:
        raise ValueError("invalid fixture pin or trusted catalog")
    allowed = catalog[ACTION]
    if not isinstance(allowed, dict) or not allowed or any(
        not SHA.fullmatch(sha) or not isinstance(label, str) for sha, label in allowed.items()
    ):
        raise ValueError("invalid trusted catalog fixture entry")
    if pin not in allowed:
        print("::error::UNAPPROVED: the synthetic PR pin is absent from the trusted catalog")
        return 1
    print("APPROVED: the synthetic PR pin matches the trusted catalog")
    return 0


def main(args: list[str]) -> int:
    if len(args) != 3 or args[0] not in {"resolve", "compare"}:
        raise ValueError("expected resolve or compare and two file paths")
    action = resolve if args[0] == "resolve" else compare
    return action(Path(args[1]), Path(args[2]))


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except HTTPError as exc:
        print(f"::error::UNVERIFIABLE: GitHub returned HTTP {exc.code}")
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        print("::error::UNVERIFIABLE: event, immutable PR data, or catalog could not be verified")
    sys.exit(2)
