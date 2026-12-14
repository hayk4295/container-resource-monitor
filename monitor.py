"""Report CPU and memory usage from local Docker or saved Docker stats JSONL."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 5000


def percentage(value, field):
    if not isinstance(value, str) or len(value) > 20 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?%", value):
        raise ValueError(f"invalid {field}")
    parsed = float(value[:-1])
    if not 0 <= parsed <= 100000:
        raise ValueError(f"invalid {field}")
    return parsed


def parse(data):
    if len(data) > MAX_BYTES:
        raise ValueError("snapshot exceeds 4 MiB")
    output = []
    seen = set()
    for raw in data.decode("utf-8").splitlines():
        if not raw.strip():
            continue
        if len(output) >= MAX_ROWS:
            raise ValueError("snapshot exceeds 5000 containers")
        item = json.loads(raw)
        if not isinstance(item, dict):
            raise ValueError("expected one JSON object per line")
        identity, name, mem = (item.get(f) for f in ("ID", "Name", "MemUsage"))
        if not all(isinstance(value, str) and 1 <= len(value) <= 200 and value.isprintable()
                   for value in (identity, name, mem)):
            raise ValueError("invalid container ID, name, or memory display")
        if identity in seen:
            raise ValueError("duplicate container ID")
        seen.add(identity)
        output.append({"id": identity, "name": name, "memory_display": mem,
                       "cpu_percent": percentage(item.get("CPUPerc"), "CPUPerc"),
                       "memory_percent": percentage(item.get("MemPerc"), "MemPerc")})
    return output


def collect(socket_path, timeout):
    socket_path = socket_path.resolve()
    if not socket_path.is_socket():
        raise ValueError("Docker connection must be an existing local Unix socket")
    if any(ord(c) <= 32 for c in str(socket_path)):
        raise ValueError("socket path may not contain whitespace or control characters")
    env = {k: v for k, v in os.environ.items()
           if k not in {"DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"}}
    done = subprocess.run(["docker", "--host", f"unix://{socket_path}", "stats", "--no-stream", "--format", "{{json .}}"],
                          env=env, capture_output=True, timeout=timeout, check=False)
    if done.returncode:
        raise ValueError("local Docker stats failed; check daemon and read permissions")
    return done.stdout


def summarize(rows, cpu_threshold, memory_threshold):
    output = []
    for row in sorted(rows, key=lambda r: r["name"]):
        flags = []
        if row["cpu_percent"] >= cpu_threshold:
            flags.append("cpu_threshold")
        if row["memory_percent"] >= memory_threshold:
            flags.append("memory_threshold")
        output.append({**row, "flags": flags})
    return {"containers": output, "flagged": sum(bool(row["flags"]) for row in output)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group()
    source.add_argument("--input", type=Path, help="saved Docker stats JSONL; does not invoke Docker")
    source.add_argument("--socket", type=Path, help="local Unix socket (default /var/run/docker.sock)")
    p.add_argument("--timeout", type=float, default=8)
    p.add_argument("--cpu-warn", type=float, default=80)
    p.add_argument("--memory-warn", type=float, default=85)
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    try:
        if not .2 <= a.timeout <= 30 or not .1 <= a.cpu_warn <= 100000 or not .1 <= a.memory_warn <= 100:
            raise ValueError("threshold or timeout out of range")
        if a.input is None:
            data = collect(a.socket or Path("/var/run/docker.sock"), a.timeout)
        else:
            with a.input.open("rb") as f:
                data = f.read(MAX_BYTES + 1)
        summary = summarize(parse(data), a.cpu_warn, a.memory_warn)
    except (OSError, subprocess.TimeoutExpired, ValueError, RecursionError) as exc:
        print(f"Cannot report container stats: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(summary, indent=2))
    else:
        for row in summary["containers"]:
            flags = ", ".join(row["flags"]) or "below thresholds"
            print(f"{row['name']}: CPU {row['cpu_percent']:g}% | memory {row['memory_percent']:g}% "
                  f"({row['memory_display']}) | {flags}")
        print(f"{summary['flagged']} of {len(summary['containers'])} containers flagged.")
    return int(summary["flagged"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
