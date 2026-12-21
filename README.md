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
