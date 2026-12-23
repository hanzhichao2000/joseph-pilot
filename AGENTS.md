# joseph-pilot agent instructions

Use public packages and data for examples and published-strategy replications. Include a
`SOURCE.md` with the publication, edition, chapter, and published parameters for each example
notebook or strategy module.

## Strategy lessons

- For five-part series, use 01 for the idea and timing, 02 for the independent
  reference, 03 for the DAL substitution and comparison, 04 for the Joseph
  components, and 05 for the actual Batch configuration, run and account results.
- Separate signal quality, frictionless target weights and funded performance.
  Explain the benchmarks, execution assumptions and reasons for any weak evidence.
- Use the installed components and one locked Batch environment. Follow the
  documented kernel setup from a clean shell. Keep strategy parameters in YAML.
  Do not inject source paths, precompute decisions or reconstruct missing results.
- Execute changed lessons from fresh kernels. Save only outputs cleared for
  redistribution. For memory-only inputs, keep the configuration display current
  and explain what readers will see when they run the notebook.
- Check the independent reference separately from the tutorial. Verify each
  fill against its order, decision and session calendar, including later fills.
  Test incorrect timing and missing data. Keep inputs and run records outside Git.

## Local checks

Use Python 3.11 or newer. From the repository root, install the locked development environment
into a temporary directory. CI adds `--no-editable` to the locked sync below for
a non-editable install from the lock.

```sh
dev_env="$(mktemp -d)"
uv lock --check
UV_PROJECT_ENVIRONMENT="$dev_env" uv sync --locked --extra dev --extra ux --extra research --extra batch
"$dev_env/bin/ruff" check src tests tools
"$dev_env/bin/ruff" format --check src tests tools
"$dev_env/bin/mypy"
"$dev_env/bin/pytest"
"$dev_env/bin/python" tools/check_sources.py
```

Run `pre-commit run --all-files` and `pre-commit run --hook-stage pre-push --all-files`
as in CI. The public file check reads the Git index using Python 3 and Git. Update
`.github/public-files.allow` with file additions and removals. Keep files within 3,000
lines (4,000 for uv.lock). Include the nonempty public wordlist. Review unpublished material separately.
Keep internal roadmap and tracker details out of public documentation and examples.

For packaging verification, build the repository wheel and install it with its dependencies
into a separate, clean venv. Run the installed CLI from outside the checkout.

```sh
wheel_dir="$(mktemp -d)"
uv build --wheel --out-dir "$wheel_dir" .
python3 -m venv "$wheel_dir/venv"
(
    cd "$wheel_dir" || exit 1
    venv/bin/python -m pip install joseph_pilot-*.whl &&
    env -u PYTHONPATH venv/bin/joseph-pilot runtime-check --help
)
```

## Dependencies and releases

Joseph dependencies are pinned to a full commit SHA, never to a version range: of a released
upstream tag, or, until the owner confirms the formal review (the dev phase), of a commit on the
upstream's `main` whose `main` CI is green. This repository is a strategy workspace, not a
package for others to install, so it states its own dependency facts:

- Install with `uv sync --locked`, adding the extras a lesson needs. `uv.lock` fixes the resolved
  commits; a dependency upgrade refreshes the lock explicitly and verifies the CI of the selected
  upstream `main` commit.
- The direct Joseph dependencies, as declared in `pyproject.toml` (the source of truth; no SHA is
  repeated here): `joseph-dal` and its same-repository `cnequity` and `tiingo` providers follow
  upstream `@main`; `joseph-api`, `joseph-mini` (batch extra) and `joseph-alpha` (batch extra) are
  pinned to a full commit SHA, and the `joseph-api` SHA is the one declared by the selected DAL
  revision.
- Installing the wheel with pip and extras is not a supported path: pip does not use `uv.lock` and
  requires identical direct-reference strings for a package across the tree. The wheel smoke test
  under Local checks installs the core wheel only; that stays unchanged.

Keep this repository's `joseph-api` pin identical to the one declared by the selected DAL revision,
and move the pins in a release pull
request after the upstream tags exist or, in the dev phase, in an ordinary pull request that
records the SHA and the upstream pull request. In the dev phase no version bump, tag or Release
is produced. A normal `uv sync --locked` does not advance DAL; explicitly refresh its lock when
updating and verify the selected main commit's CI. A pip install of the wheel resolves `@main`
independently and does not use `uv.lock`. The dependency policy is the
`jeco-dependency-versioning` skill in `joseph-dev`.
Declare third-party dependencies with `>=` lower bounds; exact versions live in `uv.lock`.
Regenerate the lock in the same change as a dependency edit (`uv lock`; `uv lock --upgrade`
moves versions); CI fails when the lock is stale.

A release is one `release/vX.Y.Z` pull request from `main` that carries the version bump and
any re-pin. After it merges and the `main` CI is green on the merge commit, place the annotated
`vX.Y.Z` tag on that commit and create the GitHub Release with the changes since the previous
tag, the resolved dependency SHAs and the CI run. Bump the patch level when nothing of the API
changed, the minor level for backward-compatible API additions, and the major level for a
breaking change or a large rewrite. Never push a version bump to `main` directly.

## Public changes and evidence

- Use `codex/<topic>-<issue number>` for work branches.
- Keep planning issues in the internal tracker. Public PRs require approval from the private
  project lead.
- Check all public changes for vendor names, private paths and URLs, credentials, and
  proprietary strategy identifiers.
- Follow the public Joseph **Evidence and claims** contract. Attach a run manifest to the
  governing internal GitHub issue with the tested commit SHAs, data revision IDs, and CI run URL.
  Keep raw logs and evidence bundles out of this repository.
