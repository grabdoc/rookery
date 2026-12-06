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
