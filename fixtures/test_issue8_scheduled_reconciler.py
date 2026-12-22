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

import base64
import hashlib
import json
from collections import defaultdict, deque
from contextlib import nullcontext
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from fixtures import issue8_scheduled_reconciler as proof

OLD = "1" * 40
NEW = "2" * 40
OTHER = "3" * 40
PRIVATE_MARKER = "catalog-bytes-must-not-be-logged"


def blob(path, raw):
    oid = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
    return {
        "type": "file", "encoding": "base64", "path": path, "sha": oid,
        "content": base64.encodebytes(raw).decode(), "size": len(raw),
    }


def workflow(pin, comment):
    return (
        f"    - if: ${{{{ false }}}}\n      uses: {proof.ACTION}@{pin} # {comment}\n"
        "    - run: echo inert fixture\n"
    ).encode()


@pytest.fixture
def api(monkeypatch):
    responses = defaultdict(deque)
    calls = []

    def fetch(path, token):
        calls.append((token, path))
        assert responses[token, path], f"unexpected API call to {path}"
        value = responses[token, path].popleft()
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(proof, "fetch", fetch)
    return responses, calls


def set_catalog(api, monkeypatch, pin=NEW):
    responses, _ = api
    content = blob(proof.CATALOG_PATH, json.dumps({proof.ACTION: {pin: PRIVATE_MARKER}}).encode())
    monkeypatch.setattr(proof, "CATALOG_BLOB", content["sha"])
    responses["app", proof.CATALOG_READ].append(content)
    responses["app", f"repos/{proof.CATALOG_REPO}/git/commits/{proof.CATALOG_SHA}"].append(
        {"sha": proof.CATALOG_SHA}
    )
    responses["app", "installation/repositories"].append(
        {"total_count": 1, "repositories": [{"full_name": proof.CATALOG_REPO, "private": True}]}
    )


def set_prs(api, monkeypatch):
    responses, _ = api
    template = blob(proof.WORKFLOW, workflow(OLD, "old"))
    monkeypatch.setattr(proof, "BASE_BLOB", template["sha"])
    repo = f"repos/{proof.REPOSITORY}"
    responses["consumer", f"{repo}/contents/{proof.WORKFLOW}?ref={proof.BASE_SHA}"].append(template)
    endpoints = []
    for fixture in proof.FIXTURES:
        pr = {
            "number": fixture.number, "state": "open", "title": "::error::untrusted title",
            "user": {"login": fixture.actor, "type": fixture.actor_type},
            "head": {"repo": {"id": fixture.head_repo}, "ref": fixture.head_ref, "sha": fixture.head_sha},
            "base": {"repo": {"id": proof.REPOSITORY_ID}, "ref": fixture.base_ref, "sha": proof.BASE_SHA},
        }
        head = blob(proof.WORKFLOW, workflow(NEW, f"new {fixture.kind}"))
        pr_path = f"{repo}/pulls/{fixture.number}"
        diff_path = f"{repo}/compare/{proof.BASE_SHA}...{fixture.head_sha}?per_page=3"
        blob_path = f"{repo}/contents/{proof.WORKFLOW}?ref={fixture.head_sha}"
        responses["consumer", pr_path].extend([pr, json.loads(json.dumps(pr))])
        responses["consumer", diff_path].append({
            "base_commit": {"sha": proof.BASE_SHA}, "merge_base_commit": {"sha": proof.BASE_SHA},
            "status": "ahead", "total_commits": 1, "commits": [{"sha": fixture.head_sha}],
            "files": [{"filename": proof.WORKFLOW, "status": "modified", "sha": head["sha"]}],
        })
        responses["consumer", blob_path].append(head)
        endpoints.append((pr_path, diff_path, blob_path))
    return endpoints


@pytest.mark.parametrize("status,expected", [(404, 0), (200, 2), (403, 2), (302, 2)])
def test_control_requires_exact_404(monkeypatch, capsys, status, expected):
    def denied(path, token):
        assert (path, token) == (proof.CATALOG_READ, "ordinary-token")
        if status == 200:
            return nullcontext(SimpleNamespace(status=status))
        raise HTTPError("https://api.github.com/", status, PRIVATE_MARKER, {}, None)

    monkeypatch.setattr(proof, "api_request", denied)
    assert proof.negative_control("ordinary-token") == expected
    out = capsys.readouterr().out
    assert ("PASS" if expected == 0 else "UNVERIFIABLE") in out
    assert PRIVATE_MARKER not in out and "ordinary-token" not in out


@pytest.mark.parametrize("catalog_pin,verdict,expected", [(NEW, "APPROVED", 0), (OTHER, "UNAPPROVED", 1)])
def test_fixed_snapshots_with_recheck_and_separate_credentials(api, monkeypatch, capsys, catalog_pin, verdict, expected):
    set_catalog(api, monkeypatch, catalog_pin)
    endpoints = set_prs(api, monkeypatch)
    assert proof.reconcile("consumer", "app") == expected
    out = capsys.readouterr().out
    for fixture in proof.FIXTURES:
        assert f"fixture={fixture.kind} pr={fixture.number}" in out
        assert f"head={fixture.head_sha} verdict={verdict} catalog_commit={proof.CATALOG_SHA}" in out
    assert PRIVATE_MARKER not in out and "untrusted title" not in out
    for index, (pr_path, diff_path, blob_path) in enumerate(endpoints):
        assert api[1][4 + 4 * index:8 + 4 * index] == [
            ("consumer", pr_path), ("consumer", diff_path), ("consumer", blob_path), ("consumer", pr_path),
        ]


@pytest.mark.parametrize(
    "change,reason",
    [("closed", "PR_STATE"), ("foreign", "PR_HEAD"), ("stale", "PR_RECHECK"),
     ("stale-base", "PR_RECHECK"), ("extra-file", "UNSUPPORTED_DIFF"),
     ("other-edit", "WORKFLOW_SHAPE"), ("bad-workflow-bytes", "BLOB_HASH"),
     ("read-failure", "READ_FAILURE")],
)
def test_unverifiable_fixture_does_not_block_independent_cases(api, monkeypatch, capsys, change, reason):
    set_catalog(api, monkeypatch)
    pr_path, diff_path, blob_path = set_prs(api, monkeypatch)[1]
    responses, _ = api
    prs = responses["consumer", pr_path]
    comparison = responses["consumer", diff_path][0]
    if change == "closed":
        prs[0]["state"] = "closed"
    elif change == "foreign":
        prs[0]["head"]["repo"]["id"] = 1
    elif change == "stale":
        prs[1]["head"]["sha"] = OTHER
    elif change == "stale-base":
        prs[1]["base"]["sha"] = OTHER
    elif change == "extra-file":
        comparison["files"].append({"filename": "other.file", "status": "added", "sha": OTHER})
    elif change == "other-edit":
        head = blob(proof.WORKFLOW, workflow(NEW, "new") + b"    - run: untrusted new step\n")
        responses["consumer", blob_path][0] = head
        comparison["files"][0]["sha"] = head["sha"]
    elif change == "bad-workflow-bytes":
        responses["consumer", blob_path][0]["content"] = base64.b64encode(b"tampered").decode()
        responses["consumer", blob_path][0]["size"] = len(b"tampered")
    elif change == "read-failure":
        prs[0] = OSError(PRIVATE_MARKER)

    assert proof.reconcile("consumer", "app") == 2
    out = capsys.readouterr().out
    assert f"head={proof.FIXTURES[1].head_sha} verdict=UNVERIFIABLE catalog_commit={proof.CATALOG_SHA} reason={reason}" in out
    assert out.count("verdict=APPROVED") == 2
    assert PRIVATE_MARKER not in out


@pytest.mark.parametrize("failure", ["wrong-scope", "wrong-commit", "wrong-blob"])
def test_global_catalog_trust_failures_never_approve(api, monkeypatch, capsys, failure):
    set_catalog(api, monkeypatch)
    responses, calls = api
    if failure == "wrong-scope":
        responses["app", "installation/repositories"][0]["total_count"] = 2
    elif failure == "wrong-commit":
        responses["app", f"repos/{proof.CATALOG_REPO}/git/commits/{proof.CATALOG_SHA}"][0]["sha"] = OTHER
    else:
        monkeypatch.setattr(proof, "CATALOG_BLOB", OTHER)
    assert proof.reconcile("consumer", "app") == 2
    out = capsys.readouterr().out
    assert out.count("verdict=UNVERIFIABLE") == 3 and "verdict=APPROVED" not in out
    assert all(token == "app" for token, _ in calls)
