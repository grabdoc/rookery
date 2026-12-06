package dev.rookery;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

import org.springframework.ai.agent.graph.GraphAgent;
import org.springframework.ai.agent.graph.builtins.AgentNodes;
import org.springframework.ai.graph.Graph;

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

    public static void main(String[] args) {
        if (args.length != 1 || !List.of("fixture", "malformed-fixture").contains(args[0])) {
            System.err.println("Usage: rookery fixture | malformed-fixture");
            System.exit(2);
        }
        try {
            Review review = runFixture(args[0].equals("malformed-fixture"));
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

    static Review runFixture(boolean malformed) {
        var planner = AgentNodes.builder("planner").inputType(Issue.class).outputType(Plan.class)
                .action(issue -> new Plan(issue.requirement())).build();
        var implementer = AgentNodes.builder("implementer").inputType(Plan.class).outputType(Patch.class)
                .action(plan -> new Patch(plan, "return text.splitlines()[0]",
                        malformed ? "" : "return text.splitlines()[0] if text else \"\"")).build();
        var verifier = AgentNodes.builder("verifier").inputType(Patch.class).outputType(Verification.class)
                .action(Rookery::verifyUnchecked).build();
        var reviewer = AgentNodes.builder("reviewer").inputType(Verification.class).outputType(Review.class)
                .action(evidence -> {
                    boolean approved = evidence.baselineExit() == 1 && evidence.patchedExit() == 0;
                    return new Review(approved, (approved ? "Approved" : "Changes requested") + ": "
                            + evidence.patch().plan().criterion() + " (baseline exit " + evidence.baselineExit()
                            + ", patched exit " + evidence.patchedExit() + ")");
                }).build();

        var graph = Graph.builder().inputType(Issue.class).outputType(Review.class)
                .build(g -> g.edge(g.start, planner).edge(planner, implementer)
                        .edge(implementer, verifier).edge(verifier, reviewer).edge(reviewer, g.end));
        return GraphAgent.builder(graph).build()
                .result(new Issue("Return an empty first line for empty input and preserve ordinary lines")).output();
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
