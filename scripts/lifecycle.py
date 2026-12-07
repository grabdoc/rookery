"""Shared GitHub authorization, clarification, and commit evidence."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid


def api(path, *args):
    return json.loads(subprocess.check_output(["gh", "api", path, *args], text=True))


def pages(path):
    return [item for page in api(path, "--paginate", "--slurp") for item in page]


def writer(repo, user):
    permission = api(f"repos/{repo}/collaborators/{user}/permission")["permission"]
    return permission in {"admin", "maintain", "write"}


def grant(repo, number):
    issue = api(f"repos/{repo}/issues/{number}")
    if "pull_request" in issue or issue["state"] != "open" or not any(
            label["name"] == "rookery-ready" for label in issue["labels"]):
        return None
    events = pages(f"repos/{repo}/issues/{number}/events?per_page=100")
    changes = [e for e in events if e["event"] in ("labeled", "unlabeled") and e["label"]["name"] == "rookery-ready"]
    if not changes:
        return None
    last = changes[-1]
    if last["event"] != "labeled" or not last["actor"] or not writer(repo, last["actor"]["login"]):
        return None
    prompt = issue["title"] + "\n\n" + (issue["body"] or "")
    revision = hashlib.sha256(f"{last['id']}\n{prompt}".encode()).hexdigest()
    return prompt, revision


def clarified(repo, number, authorization):
    if not authorization:
        return None
    prompt, revision = authorization
    comments = pages(f"repos/{repo}/issues/{number}/comments?per_page=100")
    while True:
        marker = f"<!-- rookery:question:{revision} -->"
        questions = [c for c in comments if c["body"].startswith(marker) and writer(repo, c["user"]["login"])]
        if not questions:
            return prompt, revision
        question = questions[-1]
        answers = [c for c in comments if c["id"] > question["id"] and c["body"].startswith("/rookery answer ")
                   and writer(repo, c["user"]["login"])]
        if not answers:
            return None
        prompt += "\n\nClarification:\n" + question["body"][len(marker):].strip() + "\n" + answers[-1]["body"]
        revision = hashlib.sha256((revision + prompt).encode()).hexdigest()


def post(repo, number, body):
    return api(f"repos/{repo}/issues/{number}/comments", "-f", f"body={body}")


def decision(java, source, command, workspace, text):
    with tempfile.TemporaryDirectory(prefix="rookery-analysis-") as directory:
        request, response = Path(directory)/"request", Path(directory)/"response"
        request.write_text(text)
        subprocess.run([java, "-cp", "target/classes:target/dependency/*", "dev.rookery.Rookery",
                        command, workspace, request, response], cwd=source, check=True, timeout=240)
        raw = response.read_text().strip()
        # ACP may concatenate progress messages with the final answer. Accept a
        # complete final object, allowing only the documented presentation wrappers after it.
        result = None
        for start in re.finditer(r"\{", raw):
            try:
                parsed, end = json.JSONDecoder().raw_decode(raw[start.start():])
            except ValueError:
                continue
            suffix = raw[start.start()+end:].strip()
            if isinstance(parsed, dict) and re.fullmatch(r"(?:```\s*)?(?:</proposed_plan>)?", suffix):
                result = parsed
                break
        if result is None:
            raise ValueError("Missing final JSON object from " + command)
        keys = set(result)
        if command == "review-commit":
            valid = keys == {"approved", "findings"} and type(result["approved"]) is bool
            value = result.get("findings")
        else:
            valid = keys in ({"plan"}, {"question"})
            value = result.get("plan", result.get("question"))
        if not valid or not isinstance(value, str) or not value.strip() or len(value) > 16000:
            raise ValueError("Invalid structured response from " + command)
        return result


def verify(workspace):
    # Share only the disposable checkout. The .git worktree pointer has no backing
    # repository in the container. No host home, environment, SSH agent or Docker socket.
    image = os.environ.get("ROOKERY_VERIFY_IMAGE", "python:3.12-alpine")
    name = "rookery-verify-" + uuid.uuid4().hex
    try:
        subprocess.run(["docker", "run", "--name", name, "--rm", "--network=none", "--cap-drop=ALL",
                        "--security-opt=no-new-privileges", "--pids-limit=256", "--memory=2g",
                        "--user", f"{os.getuid()}:{os.getgid()}", "--read-only", "--tmpfs", "/tmp",
                        "--mount", f"type=bind,src={workspace},dst=/work", "-w", "/work", image,
                        "./.rookery/verify"], check=True, timeout=600)
    except (KeyboardInterrupt, subprocess.TimeoutExpired):
        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        raise


def git(workspace, *args):
    return subprocess.check_output(["git", "-C", workspace, *args], text=True).strip()


def pr_feedback(repo, pr, comments, head):
    """Only authorized change requests or checks on this head can trigger a repair."""
    events = []
    for c in comments:
        if c["body"].startswith("/rookery change ") and writer(repo, c["user"]["login"]):
            events.append((f"comment-{c['id']}-{c['updated_at']}", c["body"]))
    reviews = pages(f"repos/{repo}/pulls/{pr}/reviews?per_page=100")
    decisions = {}
    for review in reviews:
        if review["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            decisions[review["user"]["login"]] = review
    for review in decisions.values():
        if review["state"] == "CHANGES_REQUESTED" and review["commit_id"] == head and writer(repo, review["user"]["login"]):
            events.append((f"review-{review['id']}", review["body"] or "Address inline review findings."))
            for note in pages(f"repos/{repo}/pulls/{pr}/reviews/{review['id']}/comments?per_page=100"):
                events.append((f"inline-{note['id']}", note["path"] + ": " + note["body"]))
    checks = api(f"repos/{repo}/commits/{head}/check-runs?per_page=100")
    failures = {"failure", "timed_out", "action_required", "startup_failure"}
    for check in checks["check_runs"]:
        if check["conclusion"] in failures:
            events.append((f"check-{check['id']}", f"Fix failing CI check {check['name']}: {check['details_url']}"))
    for status in api(f"repos/{repo}/commits/{head}/status")["statuses"]:
        if status["state"] in {"failure", "error"}:
            events.append((f"status-{status['id']}", f"Fix failing status {status['context']}: {status['description']}"))
    return events


def maintain(repo, number, source, java, root, ledger):
    pr_path = f"repos/{repo}/pulls/{number}"
    pr = api(pr_path)
    branch = pr["head"]["ref"]
    match = re.fullmatch(r"rookery/issue-([1-9][0-9]*)", branch)
    if not match or pr["state"] != "open" or pr["head"]["repo"]["full_name"].lower() != repo.lower():
        return
    issue = int(match.group(1))
    authorization = clarified(repo, issue, grant(repo, issue))
    if not authorization:
        return
    prompt, revision = authorization
    head = pr["head"]["sha"]
    base = pr["base"]["sha"]
    me = api("user")["login"]
    comments = pages(f"repos/{repo}/issues/{number}/comments?per_page=100")
    # Bind evidence to the base as well so an advancing default branch causes a new review.
    marker = f"<!-- rookery:review:{base}:{head}:{revision} -->"
    own = [c["body"] for c in comments if c["user"]["login"] == me]
    evidence = next((c for c in reversed(own) if c.startswith(marker + "\n")), None)
    events = pr_feedback(repo, number, comments, head)
    if evidence and not events and evidence.splitlines()[1] == "Decision: approved":
        merge_gate(repo, number, base, head, revision)
        return
    store = root / "repo.git"
    subprocess.run(["gh", "repo", "clone", repo, store, "--", "--bare"], check=True)
    workspace = root / "review"
    git(store, "worktree", "add", "--quiet", "--detach", str(workspace), head)
    merge_base = git(workspace, "merge-base", base, head)
    changes = git(workspace, "diff", "--name-only", merge_base, head).splitlines()
    if any(p.lower().startswith((".github/", ".rookery/")) for p in changes):
        raise ValueError("Protected configuration changed; maintainer review required")
    def current():
        live = api(pr_path)
        return (live["state"] == "open" and live["head"]["sha"] == head and live["base"]["sha"] == base
                and clarified(repo, issue, grant(repo, issue)) == authorization)
    if evidence is None:
        try:
            verify(workspace)
            exit_code = 0
        except subprocess.CalledProcessError as failure:
            exit_code = failure.returncode
        # A reviewer receives a pristine checkout, independent of generated test outputs.
        inspection = root / "inspection"
        git(store, "worktree", "add", "--quiet", "--detach", str(inspection), head)
        result = decision(java, source, "review-commit", inspection,
                          f"Requirements:\n{prompt}\nCompare {merge_base}..{head}. Verification exit code: {exit_code}")
        approved = result["approved"] and exit_code == 0
        verdict = "approved" if approved else "changes requested"
        evidence = (f"{marker}\nDecision: {verdict}\n\nVerified `{head}` with `.rookery/verify` "
                    f"(exit {exit_code}).\n\n{result['findings']}")
        if not current():
            return
        post(repo, number, evidence)
        print(f"Reviewed {repo}#{number} at {head}: {verdict}", flush=True)
    if evidence.splitlines()[1] == "Decision: changes requested":
        events.append((f"independent-{head}", evidence))
    history = git(workspace, "log", "--format=%B", f"{merge_base}..{head}").splitlines()
    events = [(key, text) for key, text in events if f"Rookery-Event: {key}" not in history]
    if not events:
        if evidence.splitlines()[1] == "Decision: approved":
            merge_gate(repo, number, base, head, revision)
        return
    batch = hashlib.sha256((head + revision + repr(events)).encode()).hexdigest()
    attempt = int(ledger.call("repair", number, batch))
    if attempt > 3 or history.count("Rookery-Repair: true") >= 3:
        blocked = f"<!-- rookery:blocked:{head} -->"
        if not any(c.startswith(blocked) for c in own) and current():
            post(repo, number, blocked + "\nRepair limit reached. A maintainer must resolve the remaining findings.")
        return
    edit = root / "repair"
    git(store, "worktree", "add", "--quiet", "--detach", str(edit), head)
    request = root / "feedback.txt"
    request.write_text(prompt + "\n\nAddress the following feedback:\n" + "\n".join(text for _, text in events))
    subprocess.run([java, "-cp", "target/classes:target/dependency/*", "dev.rookery.Rookery",
                    "implement-issue", edit, request], cwd=source, check=True, timeout=240)
    git(edit, "add", "-A")
    files = git(edit, "diff", "--cached", "--no-renames", "--name-only", head).splitlines()
    if not files or any(p.lower().startswith((".github/", ".rookery/")) for p in files):
        raise ValueError("Repair must produce a source change outside protected configuration")
    trailers = "Rookery-Repair: true\n" + "\n".join(f"Rookery-Event: {key}" for key, _ in events)
    git(edit, "-c", "user.name=Rookery", "-c", "user.email=rookery@users.noreply.github.com",
        "commit", "-m", f"Address feedback on #{number}", "-m", trailers)
    candidate = git(edit, "rev-parse", "HEAD")
    check = root / "repair-check"
    git(store, "worktree", "add", "--quiet", "--detach", str(check), candidate)
    verify(check)
    if not current():
        raise ValueError("PR or issue changed before repair publication")
    git(edit, "push", "origin", f"{candidate}:refs/heads/{branch}")
    print(f"Verified repaired commit {candidate} on {repo}#{number}", flush=True)


def merge_gate(repo, number, base, head, revision):
    """Use the ordinary GitHub merge path with an expected head and repository opt-in."""
    repository = api(f"repos/{repo}")
    if not repository.get("permissions", {}).get("push"):
        print(f"Merge blocked for #{number}: repository write permission required", flush=True)
        return
    # Listing repository variables distinguishes an absent setting from a stale local default.
    settings = api(f"repos/{repo}/actions/variables?per_page=100")["variables"]
    policy = next((v["value"] for v in settings if v["name"] == "ROOKERY_AUTO_MERGE"), None)
    if policy not in ("true", "labeled"):
        return
    pr = api(f"repos/{repo}/pulls/{number}")
    if pr["state"] != "open" or pr["head"]["sha"] != head or pr["base"]["sha"] != base:
        return
    if pr["base"]["ref"] != repository["default_branch"]:
        return
    if policy == "labeled" and not any(label["name"] == "rookery-merge" for label in pr["labels"]):
        return
    issue = int(pr["head"]["ref"].split("-")[-1])
    def blocked(reason):
        marker = f"<!-- rookery:merge:{head}:{reason} -->"
        if not any(c["body"].startswith(marker) for c in pages(f"repos/{repo}/issues/{number}/comments?per_page=100")):
            post(repo, number, marker + "\nMerge waiting: " + reason + ".")
    live_grant = clarified(repo, issue, grant(repo, issue))
    if not live_grant or live_grant[1] != revision:
        blocked("maintainer authorization required")
        return
    view = json.loads(subprocess.check_output(["gh", "pr", "view", str(number), "--repo", repo,
            "--json", "headRefOid,baseRefOid,reviewDecision,mergeStateStatus,statusCheckRollup,isDraft"], text=True))
    if view["headRefOid"] != head or view["baseRefOid"] != pr["base"]["sha"]:
        return
    if view["reviewDecision"] in ("CHANGES_REQUESTED", "REVIEW_REQUIRED"):
        blocked("required human review outstanding")
        return
    for check in view["statusCheckRollup"]:
        if check.get("conclusion", check.get("state")) not in ("SUCCESS", "SKIPPED", "NEUTRAL"):
            blocked("checks pending or unsuccessful")
            return
    if view["isDraft"]:
        subprocess.run(["gh", "pr", "ready", str(number), "--repo", repo], check=True)
        return  # Re-read GitHub's policy evaluation on the next poll.
    if view["mergeStateStatus"] != "CLEAN":
        blocked("GitHub branch policy pending")
        return
    subprocess.run(["gh", "pr", "merge", str(number), "--repo", repo, "--merge",
                    "--match-head-commit", head], check=True)
