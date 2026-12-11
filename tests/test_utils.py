import hashlib
import io
import os
import socket
import threading

import pytest

from utils import (
    calculate_sha256,
    find_free_port,
    generate_token,
    start_tor,
    wait_for_tor_bootstrap,
)


class FakeTorProcess:
    '''Stands in for a Tor process: only its text output is used.'''

    def __init__(self, stdout):
        self.stdout = stdout


def test_sha256_matches_hashlib_across_chunks(tmp_path):
    data = os.urandom(8192 * 3 + 17)  # several 8 KiB chunks plus a partial one
    path = tmp_path / "file.bin"
    path.write_bytes(data)

    assert calculate_sha256(str(path)) == hashlib.sha256(data).hexdigest()


def test_sha256_of_empty_file(tmp_path):
    path = tmp_path / "empty"
    path.write_bytes(b"")

    assert calculate_sha256(str(path)) == hashlib.sha256(b"").hexdigest()


def test_tokens_are_random_and_url_safe():
    tokens = {generate_token() for _ in range(100)}

    assert len(tokens) == 100
    for token in tokens:
        assert len(token) >= 22  # 16 random bytes
        assert "|" not in token and "/" not in token


def test_free_port_can_be_bound():
    port = find_free_port()

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", port))


def test_bootstrap_completes_at_100_percent(capsys):
    output = io.StringIO(
        "[notice] Tor starting\n"
        "[notice] Bootstrapped 5% (conn): Connecting to a relay\n"
        "[notice] Bootstrapped 5% (conn): Connecting to a relay\n"
        "[notice] Bootstrapped 100% (done): Done\n"
    )

    wait_for_tor_bootstrap(FakeTorProcess(output), timeout_seconds=5)

    printed = capsys.readouterr().out
    assert printed.count("Tor: 5%") == 1  # repeated status printed once
    assert "Tor: 100% (done): Done" in printed


def test_bootstrap_fails_if_tor_exits_early():
    output = io.StringIO("[notice] Bootstrapped 10% (conn_done)\n")

    with pytest.raises(RuntimeError, match="exited before"):
        wait_for_tor_bootstrap(FakeTorProcess(output), timeout_seconds=5)


def test_bootstrap_times_out_when_tor_hangs():
    read_fd, write_fd = os.pipe()  # a pipe that never receives any output

    with pytest.raises(RuntimeError, match="did not finish"):
        wait_for_tor_bootstrap(FakeTorProcess(os.fdopen(read_fd)), timeout_seconds=0.3)

    # Closing the write end lets the background reader see the end of output
    os.close(write_fd)


def test_output_is_drained_after_bootstrap():
    '''Tor must never block writing logs once the bootstrap is over.'''
    read_fd, write_fd = os.pipe()
    stdout = os.fdopen(read_fd)
    writer = os.fdopen(write_fd, "w")
    writer.write("Bootstrapped 100% (done): Done\n")
    writer.flush()

    wait_for_tor_bootstrap(FakeTorProcess(stdout), timeout_seconds=5)

    # Far more than a pipe buffer holds: this blocks forever if nobody reads
    finished = threading.Event()

    def write_logs():
        writer.write("[notice] heartbeat\n" * 50_000)
        writer.flush()
        finished.set()

    threading.Thread(target=write_logs, daemon=True).start()
    assert finished.wait(timeout=10)
    writer.close()


def test_missing_tor_is_reported(monkeypatch):
    monkeypatch.setenv("PATH", "")

    with pytest.raises(RuntimeError, match="Tor is not installed"):
        start_tor(["--version"])
