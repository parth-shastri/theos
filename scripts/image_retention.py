"""Retire replaced Compose images after all services have remained healthy."""

import argparse
import fcntl
import json
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path


def docker(*arguments):
    return subprocess.check_output(
        ["docker", *arguments], text=True, stderr=subprocess.DEVNULL, timeout=120
    ).strip()


def containers():
    identifiers = docker("ps", "-aq").splitlines()
    return json.loads(docker("inspect", *identifiers)) if identifiers else []


def project_name(container):
    labels = container["Config"].get("Labels") or {}
    if str(labels.get("com.docker.compose.oneoff", "false")).lower() == "true":
        return None
    return labels.get("com.docker.compose.project")


def service_name(container):
    return (container["Config"].get("Labels") or {}).get("com.docker.compose.service")


def healthy(container):
    state = container["State"]
    return (
        state["Status"] == "running"
        and state.get("Health", {}).get("Status", "healthy") == "healthy"
    )


def save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.chmod(0o600)
    temporary.replace(path)


@contextmanager
def activation_guard(project, deploy_directory, members):
    """Docker health precedes Theos's Telegram check and manifest commit."""
    if project != "theos":
        yield True
        return
    with (deploy_directory / "deploy.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        if (deploy_directory / "pending.json").exists():
            yield False
            return
        release = json.loads((deploy_directory / "current.json").read_text())
        references = [release["image"]]
        if release.get("web_image"):
            references.append(release["web_image"])
        confirmed = {json.loads(docker("image", "inspect", ref))[0]["Id"] for ref in references}
        yield confirmed == {member["Image"] for member in members}


def signature(members):
    return sorted(
        (
            member["Id"],
            member["Image"],
            member["State"]["Status"],
            member["State"].get("Health", {}).get("Status"),
            member["State"].get("StartedAt"),
            member.get("RestartCount", 0),
        )
        for member in members
    )


def observe(path, deploy_directory, settle_seconds):
    state = json.loads(path.read_text()) if path.exists() else {"projects": {}}
    original = json.dumps(state, sort_keys=True)
    # Reload container IDs every pass. Never infer image ownership from a tag.
    snapshot = containers()
    projects = {}
    for container in snapshot:
        project = project_name(container)
        if project:
            projects.setdefault(project, []).append(container)
    for project, members in projects.items():
        record = state["projects"].setdefault(project, {"images": [], "services": []})
        current = {member["Image"] for member in members}
        record["images"] = sorted(set(record["images"]) | current)
        services = {service_name(member) for member in members}
        ready = all(healthy(member) for member in members) and set(record["services"]) <= services
        observed = json.loads(json.dumps(signature(members)))
        if record.get("signature") != observed:
            record.update(signature=observed, stable_since=time.time())
        if not ready:
            continue
        record["services"] = sorted(services)
        if time.time() - record["stable_since"] < settle_seconds:
            continue
        try:
            with activation_guard(project, deploy_directory, members) as committed:
                if not committed:
                    # Require a full healthy window after the activation commits.
                    record["stable_since"] = time.time()
                    continue
                latest = containers()
                if signature(
                    [item for item in latest if project_name(item) == project]
                ) != signature(members):
                    record["stable_since"] = time.time()
                    continue
                used = {item["Image"] for item in latest}
                existing = set(docker("image", "ls", "-aq", "--no-trunc").splitlines())
                retained = set(record["images"]) & existing
                for image in sorted(retained - used):
                    # No force: Docker also refuses removal if a container races this pass.
                    try:
                        docker("image", "rm", image)
                    except subprocess.SubprocessError:
                        print(f"Image cleanup deferred: {project} {image[7:19]}", flush=True)
                    else:
                        retained.remove(image)
                        print(f"Retired image: {project} {image[7:19]}", flush=True)
                record["images"] = sorted(retained)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            print(f"Activation confirmation unavailable: {project}", flush=True)
    if not path.exists() or json.dumps(state, sort_keys=True) != original:
        save(path, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--state", type=Path, default=Path.home() / ".local/state/theos-image-retention/state.json"
    )
    parser.add_argument("--deploy-dir", type=Path, default=Path.home() / "theos-deploy")
    parser.add_argument("--settle-seconds", type=int, default=120)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if args.settle_seconds < 120:
        parser.error("Allow at least 120 seconds of healthy service before image cleanup.")
    args.state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with args.state.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print("Compose image retention started; waiting for healthy activations.", flush=True)
        while True:
            try:
                observe(args.state, args.deploy_dir, args.settle_seconds)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                print("Image inventory unavailable; cleanup deferred.", flush=True)
                if args.once:
                    raise
            if args.once:
                return
            time.sleep(10)


if __name__ == "__main__":
    main()
