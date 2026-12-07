package dev.rookery;

import java.io.File;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.Arrays;
import java.util.Map;

import com.agentclientprotocol.sdk.spec.AcpSchema;
import org.springaicommunity.acp.harness.client.AcpHarnessClient;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.autoconfigure.EnableAutoConfiguration;
import org.springframework.boot.builder.SpringApplicationBuilder;

@EnableAutoConfiguration
class CodexImplementation {
    static Path generate(Rookery.Plan plan, Path output) {
        try {
            generateDiff(plan, output);
            return output;
        } catch (IOException failure) {
            throw new UncheckedIOException(failure);
        } catch (InterruptedException failure) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Codex interrupted", failure);
        }
    }

    private static Path requireExecutable(String name) throws IOException {
        Path path = Path.of(name);
        if (path.isAbsolute()) {
            if (Files.isRegularFile(path) && Files.isExecutable(path)) {
                return path;
            }
        } else if (path.getNameCount() == 1) {
            var match = Arrays.stream(System.getenv().getOrDefault("PATH", "").split(File.pathSeparator))
                    .filter(directory -> !directory.isBlank())
                    .map(directory -> Path.of(directory).resolve(name).toAbsolutePath())
                    .filter(candidate -> Files.isRegularFile(candidate) && Files.isExecutable(candidate))
                    .findFirst();
            if (match.isPresent()) {
                return match.get();
            }
        }
        throw new IOException("Missing required local executable: " + name);
    }

    static Path installedBridge() throws IOException {
        requireExecutable("codex");
        requireExecutable("claude");
        String configuredBridge = System.getenv("CODEX_ACP_CLI_PATH");
        return requireExecutable(configuredBridge == null || configuredBridge.isBlank()
                ? "codex-acp" : configuredBridge);
    }

    static void edit(Path workspace, Path bridge, String instruction) {
        turn(workspace, bridge, instruction, "workspace-write");
    }

    static String turn(Path workspace, Path bridge, String instruction, String mode) {
        try {
            Path home = Files.createTempDirectory("rookery-engine-home-").toRealPath();
            try {
                Path config = Files.createDirectory(home.resolve(".codex"));
                Path login = Path.of(System.getenv().getOrDefault("CODEX_HOME",
                        Path.of(System.getProperty("user.home"), ".codex").toString()), "auth.json");
                if (Files.isRegularFile(login)) {
                    Files.createSymbolicLink(config.resolve("auth.json"), login.toAbsolutePath());
                }
                Files.writeString(config.resolve("config.toml"),
                        "[features]\napps = false\n[shell_environment_policy]\ninherit = \"core\"\n"
                        + "[shell_environment_policy.set]\nGIT_ALLOW_PROTOCOL = \"\"\nGIT_TERMINAL_PROMPT = \"0\"\n");
                Files.createSymbolicLink(home.resolve("bridge"), bridge.toRealPath());
                Files.createSymbolicLink(home.resolve("codex"), requireExecutable("codex").toRealPath());
                Files.writeString(home.resolve("tool-path"), System.getenv("PATH"));
                return isolatedTurn(workspace, instruction, mode, home);
            } finally {
                deleteDirectory(home);
            }
        } catch (IOException error) {
            throw new UncheckedIOException("Could not prepare the isolated Codex home", error);
        }
    }

    private static String isolatedTurn(Path workspace, String instruction, String mode, Path home)
            throws IOException {
        var settings = Map.<String, Object>of(
                "spring.ai.acp.harness.workspace", workspace.toString(),
                "spring.ai.acp.harness.runtime", "codex",
                "spring.ai.acp.harness.mode", mode,
                "spring.ai.acp.harness.on-unsupported", "fail",
                "spring.ai.acp.harness.permissions.policy", "deny",
                "spring.ai.acp.harness.timeout", "3m",
                "spring.ai.acp.harness.runtimes.codex.command", Path.of("scripts/codex-bridge").toRealPath().toString(),
                "spring.ai.acp.harness.runtimes.codex.args[0]", home.toString());
        try (var context = new SpringApplicationBuilder(CodexImplementation.class)
                .web(WebApplicationType.NONE).properties(settings).run()) {
            var client = context.getBean(AcpHarnessClient.class);
            var result = client.prompt(instruction).call();
            if (result.completion().reason() != AcpSchema.StopReason.END_TURN) {
                throw new IllegalStateException("Codex turn stopped: " + result.completion().reason());
            }
            return result.content();
        } catch (RuntimeException failure) {
            // ACP error bodies are provider-controlled and may contain credentials.
            String diagnostic = "Codex ACP turn failed; check the installed bridge and local login";
            for (Throwable cause = failure; cause != null; cause = cause.getCause()) {
                String detail = (cause.getClass().getName() + " " + cause.getMessage())
                        .toLowerCase(java.util.Locale.ROOT);
                if (detail.contains("timeout") || detail.contains("timed out")) {
                    diagnostic = "Codex ACP turn timed out";
                    break;
                }
                if (detail.contains("cancelled") || detail.contains("canceled")) {
                    diagnostic = "Codex ACP turn cancelled";
                    break;
                }
                if (detail.contains("auth") || detail.contains("401") || detail.contains("-32000")) {
                    diagnostic = "Codex authentication required; check codex login status";
                    break;
                }
            }
            throw new IllegalStateException(diagnostic);
        }
    }

    private static void generateDiff(Rookery.Plan plan, Path output) throws IOException, InterruptedException {
        Path bridge = installedBridge();
        Path root = Files.createTempDirectory("rookery-codex-").toRealPath();
        try {
            Path workspace = Files.createDirectory(root.resolve("workspace"));
            Path original = Files.createDirectory(root.resolve("original"));
            Path changed = Files.createDirectory(root.resolve("changed"));
            Files.copy(Path.of("fixtures/first-line/first_line.py"), original.resolve("first_line.py"));
            Files.copy(original.resolve("first_line.py"), workspace.resolve("first_line.py"));
            if (new ProcessBuilder("git", "init", "--quiet").directory(workspace.toFile()).start().waitFor() != 0) {
                throw new IOException("Could not initialize disposable Git workspace");
            }
            edit(workspace, bridge, "Edit first_line.py in this workspace. " + plan.criterion()
                    + ". Change only that file. Leave it uncommitted.");
            Path source = workspace.resolve("first_line.py");
            if (!Files.isRegularFile(source, LinkOption.NOFOLLOW_LINKS) || Files.size(source) > 65536) {
                throw new IOException("Expected a regular first_line.py under 64 KiB");
            }
            Files.copy(source, changed.resolve("first_line.py"));
            Path diff = root.resolve("result.diff");
            int status = new ProcessBuilder("git", "diff", "--no-index", "--no-prefix", "--no-ext-diff", "--",
                    "original/first_line.py", "changed/first_line.py")
                    .directory(root.toFile()).redirectOutput(diff.toFile()).start().waitFor();
            if (status != 1 || Files.size(diff) == 0) {
                throw new IOException("Codex produced no usable change to first_line.py");
            }
            Files.copy(diff, output);
        } finally {
            deleteDirectory(root);
        }
    }

    private static void deleteDirectory(Path root) throws IOException {
        try (var paths = Files.walk(root)) {
            for (Path path : paths.sorted(Comparator.reverseOrder()).toList()) {
                Files.deleteIfExists(path);
            }
        }
    }
}
