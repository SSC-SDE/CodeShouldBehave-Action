"""GitHub.com public PR orchestration; none of the PR files become a worktree."""

import json
import os
import platform
import re
import resource
import signal
import subprocess
import sys
import tarfile
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

# -I excludes other import paths. Only the pinned Action supplies this module.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from summary import render

VERSION = "0.2.0-rc.6"
IMAGE = "ghcr.io/ssc-sde/csb@sha256:"
PLATFORMS = {
    "x86_64": ("amd64", "96f01a840a7acc8240d18fb01ea156b99788f0bfd82873dcdacd2b1c8f7e836b"),
    "aarch64": ("arm64", "7d351e90a50fcd0013b773568ca4ca5c4cc96101ac2cc761e66d3ab40dd4f888"),
}
HASH = re.compile(r"[0-9a-f]{40}")
SLUG = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}")
MIB = 1024 * 1024
FILES = ("index.json", "review.json", "canonical.json")

# Alpine /bin/sh in the pinned image, not a script from either revision.
ENGINE = r'''
set -eu
[ "$(uname -m)" = "$3" ]
[ "$(csb version)" = "csb $4" ]
status=0
csb review --repo /repo --base "$1" --head "$2" --allow-dirty \
    --cache-dir /tmp/cache --out-dir /tmp/review > /dev/null || status=$?
case "$status" in 0|1) ;; *) exit "$status";; esac
csb verify --dir /tmp/review > /dev/null
cd /tmp/review
# Only the bounded hero metadata, never the HTML document or source panels.
head -c 1048576 index.html | grep -o "<div class='trace' [^>]*>" | head -n 1 | head -c 1024 > trace.txt
exec tar -cf - index.json review.json canonical.json trace.txt
'''


class ReviewError(Exception):
    pass


@dataclass(frozen=True)
class Comparison:
    repository: str
    base: str
    head: str


def select(event_name, server, repository, event):
    if event_name != "pull_request" or server != "https://github.com":
        raise ReviewError("Only the GitHub.com pull_request event is supported; never use pull_request_target.")
    if not SLUG.fullmatch(repository) or repository.split("/")[1] in (".", ".."):
        raise ReviewError("Invalid workflow repository identity.")
    origin = event["repository"]
    if origin["full_name"].lower() != repository.lower():
        raise ReviewError("Event and workflow repository identities differ.")
    if origin["private"] is not False:
        return "Private repositories are outside this release's qualified public scope."
    if event["action"] not in ("opened", "synchronize", "reopened"):
        return "This PR activity does not trigger an architectural review."
    pr = event["pull_request"]
    base, head = pr["base"], pr["head"]
    if base["repo"]["id"] != origin["id"] or base["repo"]["private"] is not False:
        raise ReviewError("The base repository does not match the public workflow repository.")
    if not head["repo"] or head["repo"]["id"] != origin["id"] or head["repo"]["private"] is not False:
        return "Fork pull requests are not reviewed by this release."
    if not all(isinstance(v, str) and HASH.fullmatch(v) for v in (base["sha"], head["sha"])):
        raise ReviewError("Expected exact commit IDs in the pull request event.")
    if base["sha"] == head["sha"]:
        return "The event's base and head are identical. No comparison was run."
    return Comparison(repository, base["sha"], head["sha"])


def limits(file_bytes):
    def apply():
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (file_bytes, file_bytes))
        resource.setrlimit(resource.RLIMIT_AS, (2 * 1024 * MIB, 2 * 1024 * MIB))
    return apply


def execute(command, *, directory, env, stage, timeout, stdout=subprocess.DEVNULL, max_bytes=96 * MIB):
    with subprocess.Popen(command, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                          stdout=stdout, stderr=subprocess.DEVNULL, start_new_session=True,
                          preexec_fn=limits(max_bytes)) as child:
        try:
            code = child.wait(timeout=timeout)
        except BaseException as exc:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            if isinstance(exc, subprocess.TimeoutExpired):
                raise ReviewError(f"{stage} timed out; no successful review was published.") from None
            raise
    if code != 0:
        raise ReviewError(f"{stage} failed; no successful review was published.")


def acquire(root, selected, env):
    repo = root / "repo"
    repo.mkdir()
    git = ["git", "-c", "protocol.allow=never", "-c", "protocol.https.allow=always", "-c",
           "http.followRedirects=false", "-c", "fetch.unpackLimit=1", "-c", "fetch.fsckObjects=true"]
    execute(git + ["init", "--template="], directory=repo, env=env, timeout=5, stage="Git initialization")
    # Only the two event commits and their trees/blobs, without worktrees, other refs, or history.
    execute(git + ["fetch", "--no-tags", "--no-recurse-submodules", "--no-auto-gc", "--depth=1",
                   f"https://github.com/{selected.repository}.git", selected.base, selected.head],
            directory=repo, env=env, timeout=60, stage="Fetching the exact public PR snapshots")
    return repo


def read_report(stream):
    result = {}
    with tarfile.open(fileobj=stream, mode="r:") as archive:
        for member in archive:
            if (member.name not in (*FILES, "trace.txt") or member.name in result or not member.isfile()
                    or member.size > (1024 if member.name == "trace.txt" else MIB)):
                raise ReviewError("The engine report exceeded its allowed format or size.")
            with archive.extractfile(member) as data:
                if member.name == "trace.txt":
                    result[member.name] = data.read().decode("utf-8", "replace").rstrip("\n")
                else:
                    result[member.name] = json.load(data)
    if result.keys() != set((*FILES, "trace.txt")):
        raise ReviewError("The engine did not produce a complete report envelope.")
    result["index.json"]["guard_record"] = result["trace.txt"]
    return tuple(result[name] for name in FILES)


def analyze(root, selected, machine):
    arch, digest = PLATFORMS[machine]
    image = IMAGE + digest
    # The Git and Docker clients do not inherit runner credentials, git config, or tokens.
    env = {"PATH": "/usr/bin:/bin", "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
    docker = ["docker", "--host", "unix:///var/run/docker.sock"]
    execute(docker + ["pull", "--platform", f"linux/{arch}", image], directory=root, env=env,
            timeout=80, stage="Pulling the digest-pinned RC6 engine")
    repo = acquire(root, selected, env)
    name = "csb-review-" + uuid.uuid4().hex
    run = docker + ["run", "--pull=never", "--rm", "--name", name, "--platform", f"linux/{arch}",
                    "--network=none", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=192m",
                    "--user", f"{os.getuid()}:{os.getgid()}", "--cap-drop=ALL",
                    "--security-opt=no-new-privileges", "--cpus=2", "--memory=1g", "--memory-swap=1g",
                    "--pids-limit=96", "--ulimit=core=0", "--log-driver=none", "--env=HOME=/tmp",
                    "--volume", f"{repo}:/repo:ro", "--entrypoint", "/bin/sh", image, "-c", ENGINE,
                    "review", selected.base, selected.head, machine, VERSION]
    try:
        with tempfile.TemporaryFile(dir=root) as report:
            execute(run, directory=root, env=env, timeout=85, stdout=report, max_bytes=4 * MIB,
                    stage="Isolated RC6 review or integrity verification")
            report.seek(0)
            return read_report(report)
    finally:
        # A killed Docker client can leave an attached container; remove the exact invocation.
        subprocess.run(docker + ["rm", "-f", name], cwd=root, env=env, timeout=8, check=False,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def entry(output, env, analyze_review, render_summary):
    try:
        with open(env["GITHUB_EVENT_PATH"], "rb") as event_file:
            raw = event_file.read(5 * MIB + 1)
        if len(raw) > 5 * MIB:
            raise ReviewError("PR event exceeds the supported size.")
        selected = select(env["GITHUB_EVENT_NAME"], env["GITHUB_SERVER_URL"], env["GITHUB_REPOSITORY"], json.loads(raw))
        if isinstance(selected, str):
            output.write(f"## CodeShouldBehave · Not reviewed\n\n{selected}\n")
            return 0
        machine = platform.machine()
        if sys.platform != "linux" or machine not in PLATFORMS or os.getuid() == 0:
            raise ReviewError("Use a supported non-root Linux AMD64 or ARM64 runner with Docker.")
        # Use /tmp as a safe Docker mount source: cannot be a caller-controlled mount spec.
        with tempfile.TemporaryDirectory(prefix="csb-action-", dir="/tmp") as tmp:
            index, report, canonical = analyze_review(Path(tmp), selected, machine)
            text, failed = render_summary(index, report, canonical, selected.base, selected.head,
                                          selected.repository, env.get("CSB_REPORT_URL", ""))
        output.write(text)
        return int(failed)
    except ReviewError as exc:
        message = str(exc)  # only constant messages and stage names, never child output
    except (OSError, ValueError, TypeError, KeyError, AttributeError, tarfile.TarError, subprocess.SubprocessError):
        message = "Could not authenticate the review inputs or verify the engine result."
    output.write(f"## CodeShouldBehave · Review failed\n\n{message}\n")
    print(f"::error::{message}", file=sys.stderr)
    return 1


def interrupted(_signum, _frame):
    raise ReviewError("Review interrupted; no successful review was published.")


if __name__ == "__main__":
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, interrupted)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
        sys.exit(entry(output, os.environ, analyze, render))
