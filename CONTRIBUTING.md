# Contributing

Thanks for your interest in contributing to BrkRaw.

Please start with the contribution guide:
https://brkraw.github.io/dev/contributing.html

## Release branches

Versions are released from `release/X.Y.Z` branches (created from `main`, or
from an earlier tag for a patch line). Changes reach the branch by pull
request; prereleases and the final tag are made on the branch, and the branch
is merged to `main` afterward. See `docs/dev/releasing.md` for the steps.

## Test stages

A pull request into a branch other than `main` is tested in two environments.
Pull requests into `main` or labeled `release`, pushes to `main`, `release/**`
and `import/**`, and manual runs are tested in all ten (Python 3.8 to 3.12,
pytest 7.4 and 8). The job to watch is `tests-ok`.

The GitHub release page takes only the section of its own version from
`RELEASE_NOTES.md`, so the heading `# Release vX.Y.Z` for that version must be
there. See `docs/dev/releasing.md`.
