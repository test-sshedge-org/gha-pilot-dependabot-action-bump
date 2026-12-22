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

import contextlib
import io
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import call, patch

import issue12_status_transport as canary


BASE, HEAD, OTHER = (digit * 40 for digit in "abc")
PR, RUN_ID = 25, "1234"


def draft():
    return {
        "number": PR,
        "state": "open",
        "draft": True,
        "base": {"ref": "main", "sha": BASE, "repo": {"id": canary.REPO_ID}},
        "head": {"ref": canary.HEAD_BRANCH, "sha": HEAD, "repo": {"id": canary.REPO_ID}},
    }


class StatusTransportTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("issue12_status_transport.github")
        self.api = patcher.start()
        self.addCleanup(patcher.stop)
        capture = contextlib.redirect_stdout(io.StringIO())
        self.output = capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)
        self.env = {
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": canary.REPO,
            "GITHUB_REPOSITORY_ID": str(canary.REPO_ID),
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_WORKFLOW_REF": canary.WORKFLOW_REF,
            "GITHUB_WORKFLOW_SHA": BASE,
            "GITHUB_SHA": BASE,
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "CANARY_PR": str(PR),
            "CANARY_HEAD": HEAD,
            "CANARY_BASE": BASE,
            "GITHUB_RUN_ID": RUN_ID,
        }
        self.combined = {"sha": HEAD, "total_count": 0, "statuses": []}
        self.marker = {
            "context": canary.CONTEXT, "description": canary.DESCRIPTION, "state": "success",
            "target_url": f"https://github.com/{canary.REPO}/actions/runs/{RUN_ID}",
        }

    def test_preview_reads_only_and_outputs_the_verified_pair(self):
        self.api.return_value = draft()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output"
            canary.run("preview", {**self.env, "GITHUB_OUTPUT": str(output)})
            self.assertEqual(output.read_text(), f"head={HEAD}\nbase={BASE}\n")
        self.assertIn("no status written", self.output.getvalue())
        self.api.assert_called_once_with(f"pulls/{PR}")

    def test_wrong_workflow_context_never_reaches_github(self):
        for field, value in (
            ("GITHUB_RUN_ATTEMPT", "2"),
            ("GITHUB_REF", "refs/heads/unreviewed"),
            ("GITHUB_SHA", OTHER),
            ("GITHUB_REPOSITORY_ID", "1"),
            ("GITHUB_EVENT_NAME", "pull_request"),
        ):
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, "original manual run"):
                    canary.run("publish", {**self.env, field: value})
        self.api.assert_not_called()

    def test_writer_refuses_ineligible_prs_before_posting(self):
        fork, other_branch = deepcopy(draft()), deepcopy(draft())
        fork["head"]["repo"]["id"] = 1
        other_branch["head"]["ref"] = "dependabot/fixture"
        for pr, reason in (
            ({**draft(), "state": "closed"}, "not an open draft"),
            ({**draft(), "draft": False}, "not an open draft"),
            (fork, "not the designated"),
            (other_branch, "not the designated"),
            ({**draft(), "head": {**draft()["head"], "sha": OTHER}}, "head no longer matches"),
            ({**draft(), "base": {**draft()["base"], "sha": OTHER}}, "base no longer matches"),
        ):
            with self.subTest(reason=reason):
                self.api.reset_mock()
                self.api.return_value = pr
                with self.assertRaisesRegex(ValueError, reason):
                    canary.run("publish", self.env)
                self.api.assert_called_once_with(f"pulls/{PR}")

    def test_head_change_during_status_lookup_does_not_write(self):
        changed = draft()
        changed["head"]["sha"] = OTHER
        self.api.side_effect = [draft(), self.combined, changed]
        with self.assertRaisesRegex(ValueError, "head no longer matches"):
            canary.run("publish", self.env)
        self.assertEqual(self.api.call_args_list, [
            call(f"pulls/{PR}"), call(f"commits/{HEAD}/status?per_page=100"), call(f"pulls/{PR}"),
        ])

    def test_publish_writes_only_the_exact_head_and_does_not_duplicate_a_marker(self):
        self.api.side_effect = [draft(), self.combined, draft(), self.marker, draft()]
        canary.run("publish", self.env)
        self.assertEqual([entry for entry in self.api.call_args_list if len(entry.args) == 2], [
            call(f"statuses/{HEAD}", self.marker),
        ])
        self.assertIn("PUBLISHED", self.output.getvalue())
        self.api.reset_mock()
        self.api.side_effect = [draft(), {**self.combined, "total_count": 1, "statuses": [self.marker]}, draft()]
        canary.run("publish", self.env)
        self.assertFalse(any(len(entry.args) == 2 for entry in self.api.call_args_list))
        self.assertIn("ALREADY_PUBLISHED", self.output.getvalue())

    def test_change_during_post_is_reported_without_writing_to_the_new_head(self):
        changed = draft()
        changed["head"]["sha"] = OTHER
        self.api.side_effect = [draft(), self.combined, draft(), self.marker, changed]
        with self.assertRaisesRegex(ValueError, f"status was posted only to {HEAD}"):
            canary.run("publish", self.env)
        self.assertEqual([entry for entry in self.api.call_args_list if len(entry.args) == 2], [
            call(f"statuses/{HEAD}", self.marker),
        ])
