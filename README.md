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

## Test-only private catalog observer (not approved for deployment)

The security scan rejected this proposal's `workflow_run` trigger. Do not
merge this observer or grant it App federation. A separate [Evaluate-only
ruleset](https://github.com/organizations/test-sshedge-org/settings/rules/30141208)
now probes the identity available to an organization-managed `pull_request`
workflow. That canary does not read the catalog or exchange an App token.

The [observer](.github/workflows/issue8-live-catalog-observer.yml) processes
only the three original `pull_request` runs of the inert Dependabot action
probe: bot run `49121083114`, public fork run `49138638827`, and human run
`49139181775`. Rerunning them preserves their original PR head and actor.
The observer rechecks the open PR's exact head and origin before requesting
an App token. It compares only the fixed synthetic workflow fixture, not
arbitrary PR workflows.

No PR code or incoming artifact is checked out or executed. The checker
comes from the observer's own workflow commit, and the token is requested
only for the private synthetic catalog repository. The catalog contents
stay in the trusted job. This is report-only: do not make the observer
required, merge the three fixtures, or change Actions allowlist policy
to run this test.
