import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from monitor import collect, parse

ROOT = Path(__file__).resolve().parent
CLI = ROOT / "monitor.py"
EXAMPLE = ROOT / "docker-stats.jsonl"


def run(*args, env=None):
    return subprocess.run([sys.executable, str(CLI), *map(str, args)], env=env, capture_output=True, text=True, timeout=5)


class MonitorTests(unittest.TestCase):
    def test_real_fixture_and_multi_core_percentage(self):
        result = run("--input", EXAMPLE, "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["flagged"], 1)
        self.assertEqual(report["containers"][1]["cpu_percent"], 112.3)
        self.assertEqual(report["containers"][1]["flags"], ["cpu_threshold", "memory_threshold"])

    def test_high_threshold_returns_clear(self):
        result = run("--input", EXAMPLE, "--cpu-warn", "150", "--memory-warn", "95", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["flagged"], 0)

    def test_invalid_data_returns_error(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "bad.jsonl"
            p.write_text('{"Name":"x","CPUPerc":"NaN%"}\n')
            result = run("--input", p)
            self.assertEqual(result.returncode, 2)

    @unittest.skipUnless(os.name == "posix", "test fake Docker CLI uses POSIX shell")
    def test_executes_read_only_local_docker_adapter(self):
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            path = temp / "engine.sock"
            copied = temp / "snapshot.jsonl"
            shutil.copyfile(EXAMPLE, copied)
            docker = temp / "docker"
            docker.write_text(
                "#!/bin/sh\n"
                'test "$#" = 6 && test "$1" = --host && test "$2" = "$EXPECT_HOST" && '
                'test "$3" = stats && test "$4" = --no-stream && test "$5" = --format && '
                'test "$6" = "{{json .}}" && test -z "$DOCKER_CONTEXT" && test -z "$DOCKER_HOST" || exit 4\n'
                'cat "$SNAPSHOT"\n'
            )
            docker.chmod(0o700)
            env = dict(os.environ, PATH=str(temp) + os.pathsep + os.environ["PATH"],
                       EXPECT_HOST="unix://" + str(path.resolve()), SNAPSHOT=str(copied),
                       DOCKER_HOST="tcp://untrusted.invalid:9000", DOCKER_CONTEXT="untrusted")
            with patch.dict(os.environ, env), patch.object(Path, "is_socket", return_value=True):
                output = collect(path, timeout=3)
            self.assertEqual(parse(output)[1]["cpu_percent"], 112.3)

    def test_rejects_non_socket_before_invoking_docker(self):
        result = run("--socket", EXAMPLE)
        self.assertEqual(result.returncode, 2)
        self.assertIn("must be an existing local Unix socket", result.stderr)
