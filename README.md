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

Install the Codex ACP bridge (`@agentclientprotocol/codex-acp`, tested with 2.13.0) on that machine. Put `codex-acp` on PATH or set `CODEX_ACP_CLI_PATH` to its absolute executable path. Rookery checks the three executables before creating a workspace. Sign in to Codex as the runner account and check with `codex login status`.

For GitHub Actions, register the prepared machine as a self-hosted runner with the custom label `rookery`. From the default branch, a maintainer can dispatch **Live Codex fixture**. The Codex job uses that runner’s login. A separate GitHub-hosted job verifies the diff with the trusted fixture tests. PR checks use a scripted ACP peer and test doubles for the CLI installation checks.

For a local run, build from the repository root with the pinned JDK and have Git and Python 3 available.

```sh
java -cp 'target/classes:target/dependency/*' dev.rookery.Rookery codex-patch edit.diff
java -cp 'target/classes:target/dependency/*' dev.rookery.Rookery verify-patch edit.diff
```

Choose a fresh output filename for each attempt. The verifier reports the regression exit codes before and after the edit.
