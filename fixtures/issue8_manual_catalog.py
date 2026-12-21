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

"""Resolve the fixed test PRs as data and compare their synthetic pins."""

import base64
import json
import os
import re
import sys
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPOSITORY = "test-sshedge-org/gha-pilot-dependabot-action-bump"
REPOSITORY_ID = 1495107281
WORKFLOW = ".github/workflows/dependabot-action-probe.yml"
TEMPLATE = "7aa394a9436da49d690c55bb50ae2acc5f4c36dc"
ACTION = "sshedge71/test-allowlist-action-src2-1796737202"
SHA = re.compile(r"[a-f0-9]{40}")
USE = re.compile(
    rf"^([ \t]*uses:[ \t]*{re.escape(ACTION)}@)([a-f0-9]{{40}})(?:[ \t]+#.*)?[ \t]*$",
    re.MULTILINE,
)
LIMIT = 128 * 1024


class Fixture(NamedTuple):
    number: int
    actor: str
    actor_type: str
    head_repo: int
    head_sha: str
    base_ref: str


CASES = {
    "dependabot": Fixture(1, "dependabot[bot]", "Bot", REPOSITORY_ID, "8cfe6701b900b7bfba2d508b6b819fe48b78f7c1", "main"),
    "fork": Fixture(2, "sshedge71", "User", 1495130283, "f6118d7aa1f650a4e711d6f4608f53518091d68a", "main"),
    "human": Fixture(3, "sshedge71", "User", REPOSITORY_ID, "6eeb8428b56ea9c3bc8bfddb3d221267b7ab0691", "p10-queue-base"),
}


class Unverifiable(ValueError):
    """A fixed test input or trusted artifact did not verify."""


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
        raise Unverifiable("GitHub response exceeds the fixture size limit")
    return json.loads(body)


def workflow_at(sha: str) -> str:
    blob = fetch(f"contents/{WORKFLOW}", ref=sha)
    if not isinstance(blob, dict) or blob.get("type") != "file" or blob.get("encoding") != "base64":
        raise Unverifiable("fixture workflow is not a text file")
    return base64.b64decode("".join(blob["content"].splitlines()), validate=True).decode()


def fixture_pin(template: str, candidate: str) -> str:
    matches = list(USE.finditer(candidate))
    if len(matches) != 1 or len(list(USE.finditer(template))) != 1:
        raise Unverifiable("cannot identify one exact synthetic action pin")
    if USE.sub(r"\g<1>PIN", candidate) != USE.sub(r"\g<1>PIN", template):
        raise Unverifiable("candidate differs from the fixed fixture beyond the action pin")
    return matches[0][2]


def verify_pr(pr: object, fixture: Fixture) -> str:
    if not isinstance(pr, dict) or pr.get("state") != "open" or pr.get("number") != fixture.number:
        raise Unverifiable("expected the original open fixture PR")
    author, head, base = pr["user"], pr["head"], pr["base"]
    if (author["login"], author["type"]) != (fixture.actor, fixture.actor_type):
        raise Unverifiable("fixture PR author did not match")
    if (head["repo"]["id"], head["sha"]) != (fixture.head_repo, fixture.head_sha):
        raise Unverifiable("fixture PR origin or head changed")
    if (base["repo"]["id"], base["ref"]) != (REPOSITORY_ID, fixture.base_ref) or not SHA.fullmatch(base["sha"]):
        raise Unverifiable("fixture PR base did not match")
    return base["sha"]


def resolve(case: str, candidate_path: Path) -> int:
    if case not in CASES:
        raise Unverifiable("unknown fixed fixture case")
    fixture = CASES[case]
    base = verify_pr(fetch(f"pulls/{fixture.number}"), fixture)
    pin = fixture_pin(workflow_at(TEMPLATE), workflow_at(fixture.head_sha))
    candidate_path.write_text(pin, encoding="utf-8")
    print(f"case={case} pr={fixture.number} author={fixture.actor} base={base} head={fixture.head_sha}")
    return 0


def compare(candidate_path: Path, catalog_path: Path) -> int:
    if "GH_TOKEN" in os.environ or "GITHUB_TOKEN" in os.environ:
        raise Unverifiable("unexpected credential in the comparison step")
    pin = candidate_path.read_text(encoding="utf-8")
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if not SHA.fullmatch(pin) or not isinstance(catalog, dict) or set(catalog) != {ACTION}:
        raise Unverifiable("invalid fixture pin or trusted catalog")
    allowed = catalog[ACTION]
    if not isinstance(allowed, dict) or not allowed or any(
        not SHA.fullmatch(sha) or not isinstance(label, str) for sha, label in allowed.items()
    ):
        raise Unverifiable("invalid trusted catalog fixture entry")
    if pin not in allowed:
        print("::error::UNAPPROVED: the synthetic PR pin is absent from the trusted catalog")
        return 1
    print("APPROVED: the synthetic PR pin matches the trusted catalog")
    return 0


def main(args: list[str]) -> int:
    try:
        if len(args) == 3 and args[0] == "resolve":
            return resolve(args[1], Path(args[2]))
        if len(args) == 3 and args[0] == "compare":
            return compare(Path(args[1]), Path(args[2]))
        raise Unverifiable("expected resolve CASE PIN_PATH or compare PIN_PATH CATALOG_PATH")
    except Unverifiable as exc:
        print(f"::error::UNVERIFIABLE: {exc}")
    except HTTPError as exc:
        print(f"::error::UNVERIFIABLE: GitHub returned HTTP {exc.code}")
    except URLError:
        print("::error::UNVERIFIABLE: could not reach GitHub")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        print("::error::UNVERIFIABLE: fixture input or catalog could not be read or parsed")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
