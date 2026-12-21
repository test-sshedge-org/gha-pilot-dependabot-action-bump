# gha-pilot-dependabot-action-bump
Inert GitHub Actions Dependabot version-update pilot

## Test-only private catalog observer

The [observer](.github/workflows/issue8-live-catalog-observer.yml) processes
only the three original `pull_request` runs of the inert Dependabot action
probe: bot run `49121083114`, public fork run `49138638827`, and human run
`49139181775`. Rerunning them preserves their original PR head and actor.
The observer rechecks the open PR's exact head and origin before requesting
an App token. It compares only the fixed synthetic workflow fixture, not
arbitrary PR workflows.

The observer must land on the test repository's default branch to receive
`workflow_run` events. Set `CATALOG_READER_APP_CLIENT_ID` to the test App's
non-secret client ID. Its distinct workload federation policy must trust
only this repository, the observer workflow path on `main`, the
`workflow_run` event, and a `workflow_sha` claim equal to the exact reviewed
commit that lands. Do not trust a moving branch without the SHA condition.

No PR code or incoming artifact is checked out or executed. The checker
comes from the observer's own workflow commit, and the token is requested
only for the private synthetic catalog repository. The catalog contents
stay in the trusted job. This is report-only: do not make the observer
required, merge the three fixtures, or change Actions allowlist policy
to run this test.
