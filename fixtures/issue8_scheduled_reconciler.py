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

"""Read-only, schedule-only proof for three frozen synthetic PR snapshots."""

import base64
import hashlib
import json
import os
import re
import sys
from http.client import HTTPException
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPOSITORY = "test-sshedge-org/gha-pilot-dependabot-action-bump"
REPOSITORY_ID = 1495107281
WORKFLOW = ".github/workflows/dependabot-action-probe.yml"
BASE_SHA = "7aa394a9436da49d690c55bb50ae2acc5f4c36dc"
BASE_BLOB = "e2bd25a488dc2fe041e1ef8ac96cf60679821b8e"
CATALOG_REPO = "test-sshedge-org/gha-pilot-catalog-publication"
CATALOG_SHA = "1d3e3ca463592a1dc9ade2aac47a6f29dcaa5fa3"
CATALOG_BLOB = "3793470cf2835b20385d8fbd3b07be5b1056c4af"
CATALOG_PATH = "fixtures/trusted-catalog/fixture-actions.json"
CATALOG_READ = f"repos/{CATALOG_REPO}/contents/{CATALOG_PATH}?{urlencode({'ref': CATALOG_SHA})}"
ACTION = "sshedge71/test-allowlist-action-src2-1796737202"
SHA = re.compile(r"[0-9a-f]{40}")
USE = re.compile(
    rf"^([ \t]*uses:[ \t]*{re.escape(ACTION)}@)([a-f0-9]{{40}})(?:[ \t]+#.*)?[ \t]*$",
    re.MULTILINE,
)
LIMIT = 128 * 1024


class Fixture(NamedTuple):
    kind: str
    number: int
    actor: str
    actor_type: str
    head_repo: int
    head_ref: str
    head_sha: str
    base_ref: str


FIXTURES = (
    Fixture("dependabot", 1, "dependabot[bot]", "Bot", REPOSITORY_ID,
            "dependabot/github_actions/sshedge71/test-allowlist-action-src2-1796737202-3",
            "8cfe6701b900b7bfba2d508b6b819fe48b78f7c1", "main"),
    Fixture("fork", 2, "sshedge71", "User", 1495130283, "p09-unapproved-sha",
            "f6118d7aa1f650a4e711d6f4608f53518091d68a", "main"),
    Fixture("human", 3, "sshedge71", "User", REPOSITORY_ID, "p10-queue-candidate",
            "6eeb8428b56ea9c3bc8bfddb3d221267b7ab0691", "p10-queue-base"),
)


class Unverifiable(ValueError):
    """A pinned test input did not verify; messages are fixed reason codes."""


READ_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, HTTPException)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api_request(path: str, token: str):
    request = Request(
        f"https://api.github.com/{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="GET",
    )
    return build_opener(NoRedirect()).open(request, timeout=15)


def fetch(path: str, token: str):
    with api_request(path, token) as response:
        if response.status != 200:
            raise Unverifiable("READ_STATUS")
        body = response.read(LIMIT + 1)
    if len(body) > LIMIT:
        raise Unverifiable("READ_SIZE")
    return json.loads(body)


def negative_control(token: str) -> int:
    try:
        if not token:
            raise Unverifiable("NO_CONSUMER_TOKEN")
        with api_request(CATALOG_READ, token) as response:
            status = response.status
    except HTTPError as exc:
        status = exc.code
        exc.close()
    except READ_ERRORS:
        print("::error::UNVERIFIABLE [NEGATIVE_CONTROL]: ordinary token denial could not be verified")
        return 2
    if status != 404:
        print("::error::UNVERIFIABLE [NEGATIVE_CONTROL]: expected HTTP 404")
        return 2
    print("PASS [NEGATIVE_CONTROL]: ordinary token denied (HTTP 404)")
    return 0


def checked_blob(data: dict, path: str, expected: str) -> bytes:
    if not SHA.fullmatch(expected) or (
        data["type"], data["encoding"], data["path"], data["sha"]
    ) != ("file", "base64", path, expected):
        raise Unverifiable("BLOB_METADATA")
    blob = base64.b64decode("".join(data["content"].splitlines()), validate=True)
    # Git object identity, not a cryptographic security primitive.
    digest = hashlib.sha1(f"blob {len(blob)}\0".encode() + blob, usedforsecurity=False).hexdigest()
    if not blob or len(blob) != data["size"] or digest != expected:
        raise Unverifiable("BLOB_HASH")
    return blob


def catalog_pins(token: str) -> set[str]:
    scope = fetch("installation/repositories", token)
    repos = scope["repositories"]
    if scope["total_count"] != 1 or len(repos) != 1 or (
        repos[0]["full_name"] != CATALOG_REPO or repos[0]["private"] is not True
    ):
        raise Unverifiable("CATALOG_SCOPE")
    print("PASS [SCOPE]: only the private test catalog")
    if fetch(f"repos/{CATALOG_REPO}/git/commits/{CATALOG_SHA}", token)["sha"] != CATALOG_SHA:
        raise Unverifiable("CATALOG_COMMIT")
    data = checked_blob(fetch(CATALOG_READ, token), CATALOG_PATH, CATALOG_BLOB)
    catalog = json.loads(data)
    if not isinstance(catalog, dict) or set(catalog) != {ACTION}:
        raise Unverifiable("CATALOG_FORMAT")
    pins = catalog[ACTION]
    if not isinstance(pins, dict) or not pins or any(
        not SHA.fullmatch(sha) or not isinstance(label, str) for sha, label in pins.items()
    ):
        raise Unverifiable("CATALOG_FORMAT")
    print(f"PASS [PINNED_BLOB]: catalog_commit={CATALOG_SHA} blob={CATALOG_BLOB}")
    return set(pins)


def verify_pr(pr: dict, fixture: Fixture) -> None:
    if pr["state"] != "open" or pr["number"] != fixture.number:
        raise Unverifiable("PR_STATE")
    author, head, base = pr["user"], pr["head"], pr["base"]
    if (author["login"], author["type"]) != (fixture.actor, fixture.actor_type):
        raise Unverifiable("PR_AUTHOR")
    if (head["repo"]["id"], head["ref"], head["sha"]) != (
        fixture.head_repo, fixture.head_ref, fixture.head_sha
    ):
        raise Unverifiable("PR_HEAD")
    if (base["repo"]["id"], base["ref"], base["sha"]) != (REPOSITORY_ID, fixture.base_ref, BASE_SHA):
        raise Unverifiable("PR_BASE")


def workflow_at(sha: str, blob: str, token: str) -> str:
    data = fetch(f"repos/{REPOSITORY}/contents/{WORKFLOW}?{urlencode({'ref': sha})}", token)
    return checked_blob(data, WORKFLOW, blob).decode("utf-8")


def fixture_pin(template: str, candidate: str) -> str:
    original, proposed = list(USE.finditer(template)), list(USE.finditer(candidate))
    if len(original) != 1 or len(proposed) != 1 or original[0][2] == proposed[0][2]:
        raise Unverifiable("WORKFLOW_PIN")
    if USE.sub(r"\g<1>PIN", candidate) != USE.sub(r"\g<1>PIN", template):
        raise Unverifiable("WORKFLOW_SHAPE")
    return proposed[0][2]


def reconcile_fixture(fixture: Fixture, template: str, pins: set[str], token: str) -> str:
    endpoint = f"repos/{REPOSITORY}/pulls/{fixture.number}"
    verify_pr(fetch(endpoint, token), fixture)
    diff = fetch(f"repos/{REPOSITORY}/compare/{BASE_SHA}...{fixture.head_sha}?per_page=3", token)
    commits, files = diff["commits"], diff["files"]
    if (
        (diff["base_commit"]["sha"], diff["merge_base_commit"]["sha"], diff["status"])
        != (BASE_SHA, BASE_SHA, "ahead")
        or not 1 <= len(commits) == diff["total_commits"] <= 3
        or commits[-1]["sha"] != fixture.head_sha
        or len(files) != 1
        or (files[0]["filename"], files[0]["status"]) != (WORKFLOW, "modified")
    ):
        raise Unverifiable("UNSUPPORTED_DIFF")
    pin = fixture_pin(template, workflow_at(fixture.head_sha, files[0]["sha"], token))
    try:
        verify_pr(fetch(endpoint, token), fixture)
    except READ_ERRORS:
        raise Unverifiable("PR_RECHECK") from None
    return "APPROVED" if pin in pins else "UNAPPROVED"


def log(fixture: Fixture, verdict: str, reason: str) -> None:
    print(
        f"fixture={fixture.kind} pr={fixture.number} base={BASE_SHA} head={fixture.head_sha} "
        f"verdict={verdict} catalog_commit={CATALOG_SHA} reason={reason}"
    )


def reconcile(consumer: str, app: str) -> int:
    try:
        if not consumer or not app:
            raise Unverifiable("NO_TOKEN")
        pins = catalog_pins(app)
        template = workflow_at(BASE_SHA, BASE_BLOB, consumer)
    except READ_ERRORS as exc:
        for fixture in FIXTURES:
            log(fixture, "UNVERIFIABLE", str(exc) if isinstance(exc, Unverifiable) else "READ_FAILURE")
        return 2

    result = 0
    for fixture in FIXTURES:
        try:
            verdict = reconcile_fixture(fixture, template, pins, consumer)
        except READ_ERRORS as exc:
            log(fixture, "UNVERIFIABLE", str(exc) if isinstance(exc, Unverifiable) else "READ_FAILURE")
            result = 2
        else:
            log(fixture, verdict, "CATALOG_MATCH" if verdict == "APPROVED" else "PIN_ABSENT")
            if verdict == "UNAPPROVED":
                result = max(result, 1)
    return result


if __name__ == "__main__":
    if sys.argv[1:] == ["control"]:
        sys.exit(negative_control(os.environ.get("GH_TOKEN", "")))
    if sys.argv[1:] == ["reconcile"]:
        sys.exit(reconcile(os.environ.get("GH_TOKEN", ""), os.environ.get("CATALOG_TOKEN", "")))
    sys.exit("UNVERIFIABLE [USAGE]: expected control or reconcile")
