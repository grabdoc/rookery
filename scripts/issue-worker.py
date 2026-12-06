"""GitHub issue intake and publication for the reusable Rookery workflow."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

LABEL = "rookery-ready"


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def api(path, *args):
    return json.loads(run("gh", "api", path, *args))


def pages(path):
    return [item for page in api(path, "--paginate", "--slurp") for item in page]


def ready(repo, number, *, report_pr=False):
    branch = f"rookery/issue-{number}"
    prs = api(f"repos/{repo}/pulls?state=all&head={repo.split('/')[0]}:{branch}")
    if prs:
        if report_pr:
            output("pr", prs[0]["html_url"])

        print(f"#{number} already has {prs[0]['html_url']}", file=sys.stderr)
        return None
    issue = api(f"repos/{repo}/issues/{number}")
    if ("pull_request" in issue or issue["state"] != "open"
            or LABEL not in [label["name"] for label in issue["labels"]]):
        return None
    events = pages(f"repos/{repo}/issues/{number}/events?per_page=100")
    grants = [event for event in events if event["event"] in ("labeled", "unlabeled")
              and event["label"]["name"] == LABEL]
    if not grants or grants[-1]["event"] != "labeled" or not grants[-1]["actor"]:
        return None
    actor = grants[-1]["actor"]["login"]
    permission = api(f"repos/{repo}/collaborators/{actor}/permission")["permission"]
    if permission not in ("admin", "maintain", "write"):
        return None
    prompt = issue["title"] + "\n\n" + (issue["body"] or "")
    revision = hashlib.sha256(f"{grants[-1]['id']}\n{prompt}".encode()).hexdigest()
    return prompt, revision


def output(name, value):
    print(f"{name}={value}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
            print(f"{name}={value}", file=stream)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["scan", "claim", "publish"])
    parser.add_argument("repo")
    parser.add_argument("--issue", type=int)
    parser.add_argument("--prompt", type=Path)
    parser.add_argument("--revision")
    parser.add_argument("--base")
    parser.add_argument("--evidence")
    args = parser.parse_args()
    repo, number = args.repo, args.issue
    if args.command == "scan":
        candidates = ([number] if number else [i["number"] for i in
                      pages(f"repos/{repo}/issues?labels={LABEL}&state=open&per_page=100") if "pull_request" not in i])
        output("issues", json.dumps([n for n in candidates if ready(repo, n)][:100]))
        return
    grant = ready(repo, number, report_pr=args.command == "claim")
    if not grant:
        output("eligible", "false")
        return
    prompt, revision = grant
    if args.command == "claim":
        args.prompt.write_text(prompt)
        output("revision", revision)
        output("eligible", "true")
        return
    if revision != args.revision:
        sys.exit("Issue text or maintainer authorization changed since implementation")
    branch = f"rookery/issue-{number}"
    base_branch = api(f"repos/{repo}")["default_branch"]
    if run("git", "rev-parse", "HEAD") != args.base:
        sys.exit("Publication checkout does not match the verified base")
    files = subprocess.check_output(["git", "diff", "--cached", "--name-only", "-z"]).split(b"\0")
    if not any(files) or any(f.lower().startswith((b".github/", b".rookery/")) for f in files):
        sys.exit("Expected a source change outside GitHub and Rookery configuration")
    tree = run("git", "write-tree")
    ref = f"refs/heads/{branch}"
    existing = run("git", "ls-remote", "origin", ref)
    if existing:
        run("git", "fetch", "origin", ref)
        if (run("git", "show", "-s", "--format=%T", "FETCH_HEAD") != tree
                or run("git", "show", "-s", "--format=%P", "FETCH_HEAD") != args.base):
            sys.exit("Existing issue branch differs from the verified change")
    else:
        run("git", "-c", "user.name=Rookery", "-c", "user.email=rookery@users.noreply.github.com",
            "commit", "-m", f"Implement issue #{number}")
        run("git", "push", "origin", f"HEAD:{ref}")
    body = f"Closes #{number}.\n\nVerified with the repository's .rookery/verify command.\n\n{args.evidence}"
    pr = api(f"repos/{repo}/pulls", "-f", f"title=Resolve #{number}: {prompt.splitlines()[0]}",
             "-f", f"body={body}", "-f", f"head={branch}", "-f", f"base={base_branch}", "-F", "draft=true")
    print(pr["html_url"])


if __name__ == "__main__":
    main()
