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

A maintainer can run **Actions → Live Codex fixture → Run workflow** once the workflow is on the default branch. Configure the repository Actions secret `OPENAI_API_KEY` first. The implementation job uses the Spring AI Community ACP Harness Client 0.8.1 and its pinned Codex ACP adapter 2.13.0. The turn has a three-minute timeout. Cancelling the workflow stops the runner jobs.

Codex receives the first-line plan in a temporary Git workspace. The job uploads the diff for `first_line.py`. A second runner applies the diff to the original fixture and executes the project's checks without the model credential. Both jobs have read-only repository permissions. PR checks exercise the same Java adapter with a scripted ACP peer.

To run the live fixture locally, use Java 25, Python 3, Git and Node.js with npx. From the repository root, after building, use the existing Codex login (`codex login status`) with `OPENAI_API_KEY` unset, or supply the key for an isolated API-key session. The harness starts the pinned `codex-acp` package via npx; a preinstalled bridge can be selected with `CODEX_ACP_CLI_PATH`. A GitHub-hosted runner starts with its own credentials environment.

```sh
java -cp 'target/classes:target/dependency/*' dev.rookery.Rookery codex-patch edit.diff
env -u OPENAI_API_KEY java -cp 'target/classes:target/dependency/*' dev.rookery.Rookery verify-patch edit.diff
```

Choose a fresh output filename for each attempt. The verifier reports the regression exit codes before and after the edit.
