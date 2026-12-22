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
