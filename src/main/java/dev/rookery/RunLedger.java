package dev.rookery;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.SQLException;

/** Local watcher checkpoints. Each invocation commits one transition before returning. */
public final class RunLedger {
    public static void main(String[] args) throws Exception {
        try (var db = DriverManager.getConnection("jdbc:h2:file:" + args[0])) {
            db.createStatement().execute("""
                    CREATE TABLE IF NOT EXISTS runs (
                        issue INT PRIMARY KEY, revision VARCHAR NOT NULL, base_sha VARCHAR NOT NULL,
                        branch VARCHAR NOT NULL, stage VARCHAR NOT NULL, attempts INT NOT NULL,
                        patch BLOB, pr_url VARCHAR)
                    """);
            String op = args[1];
            if (op.equals("pending")) {
                try (var query = db.createStatement();
                     var rows = query.executeQuery("SELECT issue FROM runs WHERE stage='verified' ORDER BY issue")) {
                    while (rows.next()) System.out.println(rows.getInt(1));
                }
                return;
            }
            int issue = Integer.parseInt(args[2]);
            switch (op) {
                case "read" -> {
                    try (var query = db.prepareStatement("SELECT revision,base_sha,stage,attempts FROM runs WHERE issue=?")) {
                        query.setInt(1, issue);
                        try (var row = query.executeQuery()) {
                            if (row.next()) System.out.printf("%s %s %s %d%n", row.getString(1), row.getString(2),
                                    row.getString(3), row.getInt(4));
                        }
                    }
                }
                case "begin" -> {
                    try (var stmt = db.prepareStatement("""
                            MERGE INTO runs (issue,revision,base_sha,branch,stage,attempts,patch,pr_url)
                            KEY(issue) VALUES (?,?,?,?,'implementing',?,NULL,NULL)
                            """)) {
                        stmt.setInt(1, issue);
                        stmt.setString(2, args[3]);
                        stmt.setString(3, args[4]);
                        stmt.setString(4, "rookery/issue-" + issue);
                        stmt.setInt(5, Integer.parseInt(args[5]));
                        stmt.executeUpdate();
                    }
                }
                case "verify" -> {
                    try (var stmt = db.prepareStatement("UPDATE runs SET stage='verified',patch=? WHERE issue=? AND revision=?")) {
                        stmt.setBinaryStream(1, System.in);
                        stmt.setInt(2, issue);
                        stmt.setString(3, args[3]);
                        if (stmt.executeUpdate() != 1) throw new SQLException("No matching implementation attempt");
                    }
                }
                case "patch" -> {
                    try (var query = db.prepareStatement("SELECT patch FROM runs WHERE issue=? AND stage='verified'")) {
                        query.setInt(1, issue);
                        try (var row = query.executeQuery()) {
                            if (!row.next()) throw new SQLException("No verified patch for issue " + issue);
                            try (var stream = row.getBinaryStream(1)) { stream.transferTo(System.out); }
                        }
                    }
                }
                case "published", "inactive" -> {
                    try (var stmt = db.prepareStatement("UPDATE runs SET stage=?,pr_url=? WHERE issue=?")) {
                        stmt.setString(1, op);
                        stmt.setString(2, op.equals("published") ? args[3] : null);
                        stmt.setInt(3, issue);
                        stmt.executeUpdate();
                    }
                }
                default -> throw new IllegalArgumentException("Unknown ledger operation " + op);
            }
        }
    }
}
