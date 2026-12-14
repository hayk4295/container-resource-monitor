# Container Resource Monitor

A one-shot Python CLI for reviewing Docker container CPU and memory usage. It compares Docker's reported percentages against configurable thresholds without restarting, changing, or exec'ing into containers. No HTTP or remote Docker context is supported.

Python 3.10+ with no dependencies. Try the offline sample:

    python monitor.py --input docker-stats.jsonl --json

The example exits 1 because the worker crosses both thresholds. The tool accepts Docker stats output using `--format "{{json .}}"` on stdin-independent saved files; use strict JSONL, not a table. It shows memory usage as Docker displays it, plus `CPUPerc` and `MemPerc`. CPU above 100% is valid on multi-core hosts.

## Check running containers

With Docker CLI and a running daemon accessible via local Unix socket:

    python monitor.py --cpu-warn 100 --memory-warn 85

The default socket is `/var/run/docker.sock`; use `--socket PATH` for a local rootless daemon. The command ignores Docker host/context and TLS environment overrides. Only run against a socket you're authorized to use; membership with Docker access can itself be privileged. Windows named pipes and remote daemons are not supported. On systems without a local Unix socket use the offline mode.

The monitor limits command time, accepts at most 4 MiB of JSONL and 5,000 containers, and never uploads statistics. Exit codes: 0 no flagged containers, 1 at least one threshold met or exceeded, 2 bad input or Docker unavailable. Empty snapshots are valid and report zero containers. This is a snapshot, not a load test or continuous collector. Service names can be private.

## Exercise

Change the CPU threshold to 125 using the example. Confirm the worker's CPU flag clears but its memory flag remains. Then set both thresholds high enough to clear the worker and compare the exit codes.

## Tests

    python -m unittest discover -v

Offline fixtures test real CLI entrypoints. The live command adapter is tested against a fake executable and a mocked socket precheck; no daemon is launched by the test suite.
