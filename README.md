# Rookery

<img src="assets/rookery.png" alt="Three rooks flying in formation" width="192">

A team of AI engineering agents for the software development lifecycle, running on GitHub Actions.

The [v0.1 milestone](https://github.com/grabdoc/rookery/milestone/1) tracks the first release, from a labeled issue through implementation, verification, review and merge under the repository's permissions.

## Run the offline fixture

From the repository root, use the Temurin JDK pinned in `.java-version` and Python 3.

```sh
./mvnw verify
java -cp 'target/classes:target/dependency/*' dev.rookery.Rookery fixture
```

Four typed Spring AI graph nodes plan, implement, verify and review a scripted fix for empty input. The verifier runs the same Python checks before and after applying the change in a temporary directory. The baseline traceback is expected. The reviewer prints the decision and both exit codes. The fixture runs locally without provider credentials after Maven downloads its dependencies.

Use `malformed-fixture` in place of `fixture` to exercise a rejected implementation handoff. The CLI prints the invalid field requirement and exits with status 1.

## Run the live Codex fixture

Live engineering work runs on a machine with both the Codex CLI (`codex`) and Claude Code CLI (`claude`) on the runner account’s PATH. The current implementation role uses Codex. Claude Code execution is planned.

For a fresh npm-based installation, pin the qualified versions with `npm install -g @openai/codex@0.174.0 @agentclientprotocol/codex-acp@2.13.0`. Put `codex-acp` on PATH or set `CODEX_ACP_CLI_PATH` to its absolute executable path. Rookery checks the three executables before creating a workspace. Sign in to Codex as the runner account and check with `codex login status`.

For GitHub Actions, register the prepared machine as a self-hosted runner with the custom label `rookery`. From the default branch, a maintainer can dispatch **Live Codex fixture**. The Codex job uses that runner’s login. A separate GitHub-hosted job verifies the diff with the trusted fixture tests. PR checks use a scripted ACP peer and test doubles for the CLI installation checks.

For a local run, build from the repository root with the pinned JDK and have Git and Python 3 available.

```sh
java -cp 'target/classes:target/dependency/*' dev.rookery.Rookery codex-patch edit.diff
java -cp 'target/classes:target/dependency/*' dev.rookery.Rookery verify-patch edit.diff
```

Choose a fresh output filename for each attempt. The verifier reports the regression exit codes before and after the edit.

## Run one issue on your laptop

From a committed Rookery checkout, set `JAVA_HOME` to the JDK in `.java-version`, authenticate GitHub CLI, and configure the local clients and ACP bridge as above. The target repository needs an executable `.rookery/verify` and a maintainer-applied `rookery-ready` label on the issue.

```sh
./rookery run --repo OWNER/REPO --issue 3
```

The command builds the committed engine in a temporary worktree. It edits, verifies, and publishes from separate target worktrees pinned to the same base commit. A passing run opens a draft PR. Repeating the command for the labeled issue prints the existing PR link before starting a build. The command exits after one issue; it does not install a background process.

## Watch a repository on your laptop

```sh
./rookery watch --repo OWNER/REPO
```

The foreground watcher builds the engine once, polls every 60 seconds, and processes one eligible issue at a time. Use `--interval SECONDS` to change the wait or Ctrl-C to stop. Polls with no eligible issues make no model calls.

Both local commands checkpoint the issue revision, base commit, branch, implementation attempt count, verified binary patch and PR URL in embedded H2 under `$XDG_STATE_HOME/rookery/OWNER/REPO` (default `~/.local/state/rookery/OWNER/REPO`). Restart the watcher with the same state directory to resume. An interrupted implementation is retried up to three times per issue revision. After verification, recovery reuses the stored patch, checks the published branch against its expected parent and tree, and reconciles an existing PR. Editing the issue or reapplying its label authorizes a new revision. On an empty state directory, a pushed branch carrying the current issue revision is independently verified before publication. Conflicting remote branches are preserved for maintainer inspection.

## Planning, review and feedback on the laptop

The planner reads the issue and returns acceptance criteria or a clarification question. Answer in the issue with `/rookery answer YOUR ANSWER` using an account with write access. The watcher skips the unanswered revision and resumes after an authorized answer or an issue edit.

The local worker runs the target's `.rookery/verify` in a Docker container on the laptop. Start Docker and prepare a suitable image (default `python:3.12-alpine`, configurable with `ROOKERY_VERIFY_IMAGE`). Put dependencies in the image beforehand; verification runs offline. Only the disposable worktree is mounted. The container receives no GitHub or model credentials.

The watcher independently reviews open Rookery PRs. For one PR use `./rookery review --repo OWNER/REPO --pr NUMBER`. Review evidence names the tested commit, command, exit code and findings. A changed head triggers new verification and a separate Codex review session. A maintainer may request changes with a GitHub changes-requested review or `/rookery change REQUEST` on the PR. Failed checks and independent review findings can also trigger revisions. Repair commits carry event IDs so replay skips completed work. A repeated failure reaches a blocked state after three attempts.

## Optional merge and removal

By default Rookery opens draft PRs. To opt in, set the GitHub repository Actions variable `ROOKERY_AUTO_MERGE` to `labeled` and label selected PRs `rookery-merge`, or set it to `true` to evaluate all authorized Rookery PRs. The laptop identity needs repository write access and permission to read repository variables. Rookery checks the default branch, current head, independent review, GitHub review decision and check results, marks an eligible draft ready, then re-evaluates GitHub's merge state on a later poll. The merge uses the expected head SHA and ordinary repository rules.

To stop local processing, stop the foreground watcher. Remove the `rookery-ready` label to revoke an issue grant. Remove the merge variable to turn off automatic merging. For uninstall, remove the optional caller workflow from the target, stop local Rookery processes, and archive or delete that repository's H2 directory after deciding whether to retain verified patches and recovery history.

The laptop pilot used Codex CLI 0.174.0, codex-acp 2.13.0, and Spring ACP Harness Client 0.8.1. Each ACP turn starts with a fresh home and links the installed Codex file-based login. The launcher supplies the tool path and model login, drops the publisher environment, and disables Git transports. Implementation uses workspace-write mode and denies escalation requests. Planning and review use read-only mode. The signed-in fixture `python3 tests/live_engine_isolation.py` checks the actual engine shell against synthetic publisher credentials and a host-side listener. The Codex turn defaults to three minutes. Authentication errors, cancellation and timeout produce distinct diagnostics.

## Work from a labeled issue

Install the [caller workflow](examples/rookery.yml) as `.github/workflows/rookery.yml` in a target repository. Replace each `ROOKERY_COMMIT` with the same full Rookery commit SHA. Give that repository access to a dedicated self-hosted runner labeled `rookery` with the live prerequisites above. Enable **Allow GitHub Actions to create and approve pull requests** in the target repository's Actions settings. The worker opens draft PRs.

Commit an executable `.rookery/verify` script on the target's default branch. It runs from the patched checkout on a fresh Ubuntu runner and must return zero for publication. Create the `rookery-ready` label and have a maintainer with write access apply it to an issue describing the expected behavior. The workflow also supports manual dispatch and an hourly scan for missed issues.

Rookery checks the latest label grant and the current issue content again before publishing. Runs for an issue share a concurrency group and branch name. Replaying an issue that already has a Rookery PR skips it. Run implementation only on a dedicated machine approved to execute work from the selected repository.
