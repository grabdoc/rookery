package dev.rookery;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import org.springframework.ai.agent.graph.GraphAgent;
import org.springframework.ai.agent.graph.builtins.AgentNodes;
import org.springframework.ai.graph.Graph;
import org.springframework.ai.graph.Node;

public final class Rookery {
    record Issue(String requirement) {}
    record Plan(String criterion) {}
    record Patch(Plan plan, String before, String after) {
        Patch {
            if (before == null || before.isBlank() || after == null || after.isBlank()) {
                throw new IllegalArgumentException("Implementation handoff requires nonblank before and after text");
            }
        }
    }
    record Verification(Patch patch, int baselineExit, int patchedExit) {}
    record Review(boolean approved, String summary) {}

    private static final Issue FIXTURE = new Issue("Return an empty first line for empty input and preserve ordinary lines");

    public static void main(String[] args) {
        if (args.length == 4 && (args[0].equals("plan-issue") || args[0].equals("review-commit"))) {
            try {
                Path workspace = Path.of(args[1]).toRealPath();
                String instruction = args[0].equals("plan-issue")
                        ? "Inspect the repository and issue. If a consequential product decision is missing, "
                                + "return JSON with one nonempty string field question. Otherwise return JSON with "
                                + "one string field plan describing the change and observable acceptance criteria."
                        : "Independently review the actual git diff against the requirements supplied below. "
                                + "Identify correctness, compatibility or missing coverage with file-specific findings. "
                                + "Return JSON with boolean approved and a nonempty string findings. "
                                + "Request changes for actionable defects.";
                String result = CodexImplementation.turn(workspace, CodexImplementation.installedBridge(),
                        instruction + " Inspect only. Return a single JSON object without markdown.\n\n"
                                + Files.readString(Path.of(args[2])), "read-only");
                Files.writeString(Path.of(args[3]), result);
            } catch (Exception failure) {
                System.err.println("Coding agent analysis failed: " + failure.getMessage());
                System.exit(1);
            }
            return;
        }
        if (args.length == 3 && args[0].equals("implement-issue")) {
            try {
                Path workspace = Path.of(args[1]).toRealPath();
                Plan plan = new Plan(Files.readString(Path.of(args[2])));
                CodexImplementation.edit(workspace, CodexImplementation.installedBridge(),
                        "Implement the following GitHub issue in the existing checkout. Leave the edits in the "
                        + "working tree. Do not commit, publish, or change CI or Rookery configuration.\n\n"
                        + plan.criterion());
            } catch (Exception failure) {
                System.err.println("Issue implementation failed: " + failure.getMessage());
                System.exit(1);
            }
            return;
        }
        boolean generate = args.length == 2 && args[0].equals("codex-patch");
        boolean verifyDiff = args.length == 2 && args[0].equals("verify-patch");
        if (!generate && !verifyDiff && (args.length != 1 || !List.of("fixture", "malformed-fixture").contains(args[0]))) {
            System.err.println("Usage: rookery fixture | malformed-fixture | codex-patch FILE | verify-patch FILE");
            System.exit(2);
        }
        try {
            if (generate) {
                generatePatch(Path.of(args[1]));
                return;
            }
            Review review = verifyDiff ? reviewPatch(readDiff(Path.of(args[1])))
                    : runFixture(args[0].equals("malformed-fixture"));
            System.out.println(review.summary());
            if (!review.approved()) {
                System.exit(1);
            }
        } catch (Exception failure) {
            Throwable cause = failure;
            while (cause.getCause() != null) {
                cause = cause.getCause();
            }
            System.err.println("Fixture failed: " + cause.getMessage());
            System.exit(1);
        }
    }

    private static Node<Issue, Plan> planner() {
        return AgentNodes.builder("planner").inputType(Issue.class).outputType(Plan.class)
                .action(issue -> new Plan(issue.requirement())).build();
    }

    private static void generatePatch(Path output) {
        var plan = planner();
        var implement = AgentNodes.builder("codex").inputType(Plan.class).outputType(Path.class)
                .action(input -> CodexImplementation.generate(input, output)).build();
        var graph = Graph.builder().inputType(Issue.class).outputType(Path.class)
                .build(g -> g.edge(g.start, plan).edge(plan, implement).edge(implement, g.end));
        GraphAgent.builder(graph).build().result(FIXTURE).output();
    }

    static Review runFixture(boolean malformed) {
        var planner = planner();
        var implementer = AgentNodes.builder("implementer").inputType(Plan.class).outputType(Patch.class)
                .action(plan -> new Patch(plan, "return text.splitlines()[0]",
                        malformed ? "" : "return text.splitlines()[0] if text else \"\"")).build();
        var verifier = verifier();
        var reviewer = reviewer();
        var graph = Graph.builder().inputType(Issue.class).outputType(Review.class)
                .build(g -> g.edge(g.start, planner).edge(planner, implementer)
                        .edge(implementer, verifier).edge(verifier, reviewer).edge(reviewer, g.end));
        return GraphAgent.builder(graph).build().result(FIXTURE).output();
    }

    private static Review reviewPatch(Patch patch) {
        var verifier = verifier();
        var reviewer = reviewer();
        var graph = Graph.builder().inputType(Patch.class).outputType(Review.class)
                .build(g -> g.edge(g.start, verifier).edge(verifier, reviewer).edge(reviewer, g.end));
        return GraphAgent.builder(graph).build().result(patch).output();
    }

    private static Node<Patch, Verification> verifier() {
        return AgentNodes.builder("verifier").inputType(Patch.class).outputType(Verification.class)
                .action(Rookery::verifyUnchecked).build();
    }

    private static Node<Verification, Review> reviewer() {
        return AgentNodes.builder("reviewer").inputType(Verification.class).outputType(Review.class)
                .action(evidence -> {
                    boolean approved = evidence.baselineExit() == 1 && evidence.patchedExit() == 0;
                    return new Review(approved, (approved ? "Approved" : "Changes requested") + ": "
                            + evidence.patch().plan().criterion() + " (baseline exit " + evidence.baselineExit()
                            + ", patched exit " + evidence.patchedExit() + ")");
                }).build();
    }

    private static Patch readDiff(Path file) throws IOException, InterruptedException {
        if (!Files.isRegularFile(file) || Files.size(file) > 131072) {
            throw new IOException("Expected a Codex diff under 128 KiB");
        }
        // Apply only the fixture source in a fresh directory. Tests come from the trusted checkout.
        Path workspace = Files.createTempDirectory("rookery-apply-");
        Path source = workspace.resolve("first_line.py");
        try {
            String before = Files.readString(Path.of("fixtures/first-line/first_line.py"));
            Files.writeString(source, before);
            int exit = new ProcessBuilder("git", "apply", "--include=first_line.py", file.toAbsolutePath().toString())
                    .directory(workspace.toFile()).inheritIO().start().waitFor();
            if (exit != 0 || !Files.isRegularFile(source, java.nio.file.LinkOption.NOFOLLOW_LINKS)) {
                throw new IOException("Codex diff must apply to first_line.py");
            }
            String after = Files.readString(source);
            if (before.equals(after)) {
                throw new IOException("Codex diff did not change first_line.py");
            }
            return new Patch(new Plan(FIXTURE.requirement()), before, after);
        } finally {
            Files.deleteIfExists(source);
            Files.deleteIfExists(workspace);
        }
    }

    private static Verification verifyUnchecked(Patch patch) {
        try {
            return verify(patch);
        } catch (IOException failure) {
            throw new UncheckedIOException(failure);
        } catch (InterruptedException failure) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Verification interrupted", failure);
        }
    }

    private static Verification verify(Patch patch) throws IOException, InterruptedException {
        Path workspace = Files.createTempDirectory("rookery-first-line-");
        Path source = workspace.resolve("first_line.py");
        Path check = workspace.resolve("check.py");
        Path fixture = Path.of("fixtures", "first-line");
        try {
            Files.copy(fixture.resolve("first_line.py"), source);
            Files.copy(fixture.resolve("check.py"), check);
            String original = Files.readString(source);
            if (original.indexOf(patch.before()) < 0 || original.indexOf(patch.before()) != original.lastIndexOf(patch.before())) {
                throw new IllegalArgumentException("Implementation handoff must match exactly one source fragment");
            }
            int baseline = runChecks(workspace);
            Files.writeString(source, original.replace(patch.before(), patch.after()));
            return new Verification(patch, baseline, runChecks(workspace));
        } finally {
            Files.deleteIfExists(check);
            Files.deleteIfExists(source);
            Files.deleteIfExists(workspace);
        }
    }

    private static int runChecks(Path workspace) throws IOException, InterruptedException {
        return new ProcessBuilder("python3", "-E", "-B", "check.py")
                .directory(workspace.toFile()).inheritIO().start().waitFor();
    }
}
