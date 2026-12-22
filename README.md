<!--
  Licensed to the Apache Software Foundation (ASF) under one
  or more contributor license agreements.  See the NOTICE file
  distributed with this work for additional information
  regarding copyright ownership.  The ASF licenses this file
  to you under the Apache License, Version 2.0 (the
  "License"); you may not use this file except in compliance
  with the License.  You may obtain a copy of the License at

   http://www.apache.org/licenses/LICENSE-2.0

  Unless required by applicable law or agreed to in writing,
  software distributed under the License is distributed on an
  "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
  KIND, either express or implied.  See the License for the
  specific language governing permissions and limitations
  under the License.
-->

# gha-pilot-dependabot-action-bump
Inert GitHub Actions Dependabot version-update pilot

## Manual private catalog proof

The [manual workflow](.github/workflows/issue8-manual-catalog.yml) runs only
on `main` in this test repository. Its independent jobs check PR #1 (opened
by Dependabot), PR #2 (fork), and PR #3 (human) against frozen PR authors,
origins and head SHAs. The dispatch actor is not the PR author. The checker
comes from the reviewed workflow revision and reads only the fixed synthetic
workflow as data; it does not check out or execute PR code or consume PR
artifacts.

After review and merge, set the read-only test App's workload federation
policy to this repository, `.github/workflows/issue8-manual-catalog.yml`,
branch `main`, and **only** the `workflow_dispatch` event. Require the exact
landed commit as the `workflow_sha` claim; do not authorize a moving branch
on its own. The workflow uses the existing non-secret
`CATALOG_READER_APP_CLIENT_ID` variable and needs no PEM or App secret.
Review a new exact SHA before trusting any later revision.

Dispatch **Test-only manual catalog proof** on `main`. For each case, verify
the consumer token's HTTP 404 control, the App token's one-repository scope,
the exact checker and catalog revisions, and the App action's post-job token
revocation. The catalog contents and App token are not printed. The checker
reports `APPROVED`, `UNAPPROVED` (the read succeeded but the pin is absent),
or `UNVERIFIABLE` (trust, access, or input validation failed).

This proves private catalog access for three kinds of existing PR data. It
does not prove an automatic PR trigger, check Actions runtime permission, or
set a merge requirement.

## Scheduled OIDC canary

The [schedule-only workflow](.github/workflows/issue8-scheduled-catalog.yml)
is for `test-sshedge-org/gha-pilot-dependabot-action-bump` (ID `1495107281`)
on default branch `main`. On December 22, 2026, it is scheduled every 15
minutes at `:07`, `:22`, `:37`, and `:52` UTC from 05:07 through 09:52 UTC.
The guard skips the proof outside 05:00–10:00 UTC that day, and manual
reruns do not count. This canary does not read PRs, run PR code, or publish
reports or statuses.

1. After review and merge, confirm the existing read-only test App's
   Workload federation **Selected events** picker supports `schedule`.
   Use **only** `schedule`, this repository, branch `main`, and the exact
   workflow path above. Add `workflow_sha` equal to the reviewed **landed
   default-branch commit**, not the proposal SHA. If `schedule` is unavailable,
   stop; never select **All events**. Use the existing non-secret
   `CATALOG_READER_APP_CLIENT_ID`; no PEM or App secret is needed.
2. Wait for an original scheduled run at that SHA. GitHub can delay or drop
   scheduled runs, and a later default-branch commit no longer matches the
   policy. Require `PASS [NEGATIVE_CONTROL]` (HTTP 404), `PASS [SCOPE]` (only
   the private catalog), `PASS [PINNED_BLOB]` (pinned revision and hash), and
   `Token revoked` in the App action's post-job step. No catalog bytes or
   credentials are printed. A skip, startup failure, or `UNVERIFIABLE`
   annotation is not proof. HTTP 2xx for the ordinary token is a failed
   control. A missing or failed revocation is incomplete even if the job is
   green; the action can warn without failing the job.
3. After collecting evidence or when the window ends, disable/remove this
   workflow and remove only its federation policy. The date guard prevents
   OIDC exchange in later years even if the cron is left enabled. If the
   window is missed, review new dates and bind only the new landed SHA.

## Read-only scheduled PR reconciliation

The separate [scheduled reconciler](.github/workflows/issue8-scheduled-reconciler.yml)
leaves the manual proof and scheduled access canary unchanged. It schedules
original runs on December 22, 2026 at `:07`, `:22`, `:37`, and `:52` UTC
from 07:07 to 10:52, with a runner UTC gate of 07:00–11:00 that day.
It does not accept dispatches or reruns, and GitHub can delay or drop a
scheduled run.

- After review and landing, the test App owner must authorize **only** the
  `schedule` event, test repository, `main`, and this exact workflow path
  and landed `workflow_sha`. If selected `schedule` is unavailable or the
  window is missed, stop; do not broaden federation. It uses the existing
  non-secret `CATALOG_READER_APP_CLIENT_ID`. A later `main` commit needs new
  review and an exact-SHA grant.
- The ordinary token must receive HTTP 404 for the pinned private fixture.
  The federated token requests only the private synthetic catalog repository
  and `contents:read`. The checker verifies the exact catalog commit, checks
  the Git blob ID against the decoded bytes, and never saves the catalog.
  Verify `Token revoked` in the App action's post-job step; a revocation
  warning or missing revocation leaves the hosted proof incomplete.
- The only PR inputs are #1 (Dependabot), #2 (fork), and #3 (human). Their
  REST PR base snapshots are pinned at `7aa394a9436da49d690c55bb50ae2acc5f4c36dc`
  (`main` for #1/#2, `p10-queue-base` for #3); they are not moving branch
  tips. The checker uses only immutable base/head comparisons with one
  modified fixture workflow, reads that workflow as bytes, and rechecks the
  original PR's metadata before reporting. It does not check out or execute
  PR code, consume artifacts, or publish checks or statuses.
- Successful evidence includes the negative control, catalog scope,
  catalog commit/blob, and one result per fixture with its pinned base and
  head. `APPROVED` means the fixture pin matched; `UNAPPROVED` means a
  verified pin was absent; `UNVERIFIABLE` is not a decision, including for
  changed, unreadable, closed, or unsupported snapshots. There is no merge
  or deployment gate.

Run the mocked acceptance tests locally with
`uv run --no-project --with pytest python -m pytest fixtures/test_issue8_scheduled_reconciler.py`.

## Exact-head status transport canary

The [manual canary](.github/workflows/issue12-status-transport.yml) proves
that a status can be sent to a disposable draft PR's exact head. It is not
a policy verdict: it uses no private catalog, OIDC grant, or consumer
checker. It does not check out any PR code, read PR artifacts, set branch
rules, or touch the frozen PRs above.

1. Review and land the workflow on this test repository's `main`. Create a
   separate draft PR from `pilot/issue12-status-target` to `main` containing
   only an inert fixture change. Do not reuse one of the held fixture PRs.
2. Verify branch protection and applicable rulesets do not require
   `qcom-actions-pilot/status-transport`. Record the draft PR number and
   full head SHA. Run **Test-only exact-head status transport** on `main`
   with those inputs, leaving `publish` off. Require `PREVIEW` and verify no
   status was posted.
3. There is a separate writer job with `statuses: write`; only enable it for
   an original manual run with `publish` on after the preview succeeds. It
   rechecks the draft's base and head before posting, then verifies them
   again. Confirm the marker appears once on the intended head, links to the
   workflow run, and says **Transport proof only; policy not evaluated**.
   A head change racing the API write can leave a marker on the previous
   immutable SHA, never on a new head. Such a run is not successful proof.

The reader has no status-write permission. Neither job changes merge
requirements or grants access to the private catalog. This does not yet
publish actual checker results or prove effective lockfile targeting.

Run the transport tests without GitHub writes:

```bash
UV_NO_ENV_FILE=1 uv run --no-project python -m unittest discover -s fixtures -p test_issue12_status_transport.py -q
```
