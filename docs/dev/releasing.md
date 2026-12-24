# Releasing

This page describes the release pipeline of brkraw and how the sibling
repositories differ. brkraw is the reference implementation; the other
repositories follow the same template.

## Release flow

Every version is released from its own branch, `release/X.Y.Z`. `main` receives
only final releases (see below).

1. Create `release/X.Y.Z` from `main`. For a patch line, create it from the
   `X.Y.(Z-1)` tag. The owner may also name another earlier tag as the base
   (for example `release/0.5.0` from the tag `0.5.0b9`).
2. Changes for that version reach the branch only by pull request.
3. Open the release pull request labeled `release` with
   `scripts/release_pr.py --repo BrkRaw/brkraw --version X.Y.Z` (run it on the
   fork branch `release/X.Y.Z`; `--dry-run` prints the plan). It refreshes the
   contributors list, runs `scripts/release_prep.py` (version, `CITATION.cff`,
   README citation, `RELEASE_NOTES.md` heading), runs the tests, commits,
   pushes the branch only (never a tag) and opens the PR. `release_prep.py`
   has its own dry-run mode.
4. After the merge, `release_on_merge.yml` (it runs on pushes to `main` and to
   `release/**`) tags the tip of the pushed branch with the bare version (no
   `v` prefix). The tag is made only after the version check
   (`scripts/verify_release_version.py`: the tag equals the package version)
   and the check that `RELEASE_NOTES.md` has a section for the version
   (`scripts/release_notes_section.py`). Tag prereleases `X.Y.ZaN`, `X.Y.ZbN` or
   `X.Y.ZrcN` on `release/X.Y.Z`; they are published as GitHub pre-releases
   and to TestPyPI.
5. Tag the final `X.Y.Z` on `release/X.Y.Z`. It is published to PyPI. A final
   tag needs an earlier release candidate tag `X.Y.ZrcN` of the same version
   as an ancestor, and that release candidate must be listed on TestPyPI. An
   alpha or a beta is not enough.
6. Merge `release/X.Y.Z` to `main` by pull request, then delete the branch.

`release.yml` runs by `workflow_dispatch` only (there is no tag-push trigger)
and creates the GitHub Release; tags with an `a`, `b` or `rc` suffix are marked
as prereleases. `publish.yml` publishes with PyPI trusted publishing (OIDC, no
API tokens); the workflow file name must stay `publish.yml` because the trusted
publishers are registered for it. Docs are deployed only for final releases.
Every pull request that touches docs runs a strict docs build
(`docs-check.yml`).

`scripts/check_release_ref.py` guards `release.yml` and `publish.yml`. It
accepts a tag whose commit is on `origin/release/X.Y.Z` (X.Y.Z is the base
version of the tag, so `0.5.0b2` and `0.5.0` both map to `release/0.5.0`) or
on the main ref. For a final tag it also requires a release candidate tag
`X.Y.ZrcN` of the same version on the history of the final tag, listed on
TestPyPI (`--skip-testpypi` turns that query off). An alpha or a beta does not
count.
`--release-ref-prefix` changes the default prefix `origin/release/`. When the
release branch does not exist (for example after it was deleted), only `main`
is checked.

## Where the release workflows run

GitHub runs the copy of a workflow file from the ref the run is started on; a
start by `workflow_dispatch` without `--ref` uses the default branch, `main`.
`main` holds the last final release, so its copy can be older than the version
being released.

| Workflow | Runs from |
| --- | --- |
| `release_on_merge.yml` | the pushed branch (`main` or `release/X.Y.Z`); by hand, the branch given with `--ref` |
| `release.yml` | the released tag: `release_on_merge.yml` starts it with `--ref <tag>` |
| `publish.yml` | the released tag: `release.yml` starts it with `--ref <tag>` |
| `docs.yml` | `main`: `release.yml` starts it without `--ref` (final releases only) |

To start `release.yml` or `publish.yml` again by hand, pass `--ref <tag>`
together with `-f tag=<tag>`, so that the run uses the workflow file of that
tag. The commands are in
[Contributing](contributing.md#release-and-publishing-github-actions).
`scripts/test_workflow_refs.py` checks that no workflow starts `release.yml` or
`publish.yml` without `--ref`.

## Main keeps only final releases

`main` holds the last final release. New work goes to `release/X.Y.Z`.
Prereleases (`aN`, `bN`, `rcN`) are tags on `release/X.Y.Z` and never reach
`main`. After the final `X.Y.Z` is tagged, the release branch is merged to
`main` by pull request and deleted.

- `scripts/check_release_ref.py` accepts a prerelease tag only when its commit
  is on `origin/release/X.Y.Z`; on `main` it is refused. A final tag is
  accepted on the release branch or on the main ref.
- The CI job `main-final-only` runs on pull requests with base `main` and runs
  `scripts/check_main_version.py`. It fails when the package version is a
  prerelease, so a prerelease version cannot be merged to `main`.
- `release_on_merge.yml` finds the pull request of every pushed commit through
  the API, so a squash merge also tags (with the `release` label rule). On
  `main` it never tags a prerelease version.

## TestPyPI and PyPI

| Release kind | Example tag | Target | GitHub environment |
| --- | --- | --- | --- |
| Prerelease (a/b/rc) | `0.6.1rc2` | TestPyPI | `testpypi` |
| Final | `0.6.1` | PyPI | `pypi` |

## Continuous integration

CI (`ci.yml`) runs on pull requests, on pushes to `main`, `release/**` and
`import/**`, and by hand. The test jobs are pinned to `ubuntu-22.04`, and the
Python versions follow `requires-python` (3.8 to 3.12 for the 0.6 series).
`scripts/ci_stages.py` chooses the test stage of a run:

| Run | Test environments (Python, pytest) |
| --- | --- |
| Pull request into a branch other than `main`, without the `release` label | two: 3.8 with 7.4, and 3.12 with 8 |
| Pull request into `main`, or labeled `release`; push; manual run | ten: 3.8 to 3.12, each with pytest 7.4 and 8 |

Adding the `release` label, or moving a pull request to `main`, starts the full
run. Watch the job `tests-ok`: it is green only when every job the run needs is
green. A build job builds the sdist and wheel and runs `twine check`.
`docs-check.yml` is also pinned to `ubuntu-22.04`.

## Release page text

`release.yml` publishes on the GitHub release page only the section of the
released version, from its heading `# Release vX.Y.Z` (the tag, for example
`# Release v0.6.2b2`) to the next `# Release v` heading, followed by a link to
the full `RELEASE_NOTES.md` at that tag. The heading must be there:
`scripts/release_notes_section.py` stops the job before the release is created
when the section is missing or empty. To check it locally:

```bash
python3 scripts/release_notes_section.py --tag X.Y.Z
```

## Docs deployment

`docs.yml` builds the site with `mkdocs build --strict` and deploys it to
`BrkRaw/brkraw.github.io` on a final release (or manually). Prereleases never
deploy docs.

## Contributor refresh

`scripts/update_contributors.py` regenerates `docs/dev/contributors.md`;
`release_prep.py` calls it, so a release PR always carries a current list.

## One-time settings

These are done once by the repository owner.

- PyPI and TestPyPI: register a trusted publisher for each package, pointing to
  the repository and the workflow file `publish.yml`, with environment `pypi`
  (PyPI) or `testpypi` (TestPyPI).
- GitHub: create the environments `testpypi` and `pypi` in each repository.

### Docs deploy key

The docs deployment uses an SSH deploy key instead of a personal access token
(the old token `BRKRAW_GH_PAGES_TOKEN` expires on 2027-01-04). `docs.yml`
passes `deploy_key: ${{ secrets.BRKRAW_GH_PAGES_DEPLOY_KEY }}`.

1. Create the key pair, with no passphrase:

    ```bash
    ssh-keygen -t ed25519 -N '' -f brkraw-pages
    ```

2. Add the public key (`brkraw-pages.pub`) to the `brkraw.github.io`
   repository under Settings, Deploy keys, with **Allow write access**
   enabled.
3. Add the private key (`brkraw-pages`) as the brkraw secret
   `BRKRAW_GH_PAGES_DEPLOY_KEY`.
4. Delete the old secret `BRKRAW_GH_PAGES_TOKEN`.
5. Delete the local key files.

## Repository differences

| Repository | Notes |
| --- | --- |
| brkraw | Reference flow above; docs go to `brkraw.github.io`. |
| brkraw-viewer | Same flow with bare-version tags from now on (existing `v` tags stay); no tag-push trigger; `scripts/verify_release_version.py` is used by release_on_merge, release and publish; docs stay on the viewer repository's `gh-pages`, final releases only. |
| brkraw-fmri | `release.yml` and `publish.yml` from the same template, `workflow_dispatch` only while the repository is private; package `brkraw-fmri`; environments `testpypi` and `pypi`. |
| brkraw-backup | `ci.yml`, `release_on_merge.yml`, `release.yml`, `publish.yml` from the brkraw template; package `brkraw-backup`; brkraw is installed from git in CI. |
