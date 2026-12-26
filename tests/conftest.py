"""Run the integration against a real y623d serving a fake camera tree.

Needs the firmware repository next to this one (or Y623_FIRMWARE) and a C
compiler.
"""

import os
from pathlib import Path
import socket
import subprocess
import time

import pytest
import pytest_socket

FIRMWARE = Path(
    os.environ.get("Y623_FIRMWARE", Path(__file__).parents[2] / "y623-mainline")
)
TOKEN = "0123456789abcdef0123456789abcdef"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def local_sockets(socket_enabled):
    pytest_socket.socket_allow_hosts(["127.0.0.1"], allow_unix_socket=True)


@pytest.fixture(scope="session")
def y623d_binary(tmp_path_factory):
    out = tmp_path_factory.mktemp("bin") / "y623d"
    subprocess.run(
        ["cc", "-Wno-format-truncation", "-o", out, FIRMWARE / "userspace/tools/y623d.c"],
        check=True,
    )
    return out


class FakeCamera:
    def __init__(self, binary: Path, root: Path) -> None:
        self.binary, self.root, self.process = binary, root, None
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        for path in ("tmp", "etc", "bin", "dev", "proc/net", "proc/100", "proc/101",
                     "sys/class/net/wlan0", "record/Y623"):
            (root / path).mkdir(parents=True, exist_ok=True)
        self.write("etc/y623d.token", TOKEN + "\n")
        self.write("proc/100/comm", "camrtsp\n")
        self.write("proc/101/comm", "persond\n")
        self.write("proc/uptime", "1000.0 900.0\n")
        self.write("proc/meminfo", "MemTotal: 52000 kB\nMemAvailable: 9000 kB\n")
        self.write("proc/stat", "cpu  10 0 10 80 0 0 0 0\n")
        self.write("sys/class/net/wlan0/address", "98:03:cf:00:00:01\n")
        self.write("dev/mmcblk0p2", "")
        self.write("record/Y623/R0000001.TS", "one")
        self.write("record/Y623/R0000002.TS", "two")
        self.write("tmp/camrtsp.status",
                   "clients=0\nfps=29.9\nrec_active=1\nrec_segment=2\n")
        self.write("tmp/person.state", "person=0\nperson_last=0\n")
        self.counters(100, 200)

    def write(self, path: str, text: str) -> None:
        (self.root / path).write_text(text)

    def read(self, path: str) -> str:
        return (self.root / path).read_text()

    def counters(self, rx: int, tx: int) -> None:
        self.write("bin/wg", "#!/bin/sh\nprintf 'i\\ni\\n'\n"
                   f"printf 'p\\t-\\te\\ta\\t1\\t{rx}\\t{tx}\\t25\\n'\n")
        (self.root / "bin/wg").chmod(0o755)

    def start(self) -> None:
        env = {**os.environ, "Y623_ROOT": str(self.root), "Y623_PORT": str(self.port)}
        self.process = subprocess.Popen([self.binary], env=env)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.1).close()
                return
            except OSError:
                time.sleep(0.05)
        raise RuntimeError("y623d did not start")

    def stop(self) -> None:
        if self.process:
            self.process.kill()
            self.process.wait()
            self.process = None


@pytest.fixture
def camera(y623d_binary, tmp_path):
    fake = FakeCamera(y623d_binary, tmp_path / "root")
    yield fake
    fake.stop()
