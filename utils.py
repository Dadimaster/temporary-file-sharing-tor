import hashlib
import queue
import secrets
import signal
import socket
import subprocess
import threading
import time

TOR_BOOTSTRAP_TIMEOUT_SECONDS = 180
TOR_STOP_TIMEOUT_SECONDS = 5


def generate_token() -> str:
    '''Generates a secure random token to access the file.'''
    return secrets.token_urlsafe(16)


def calculate_sha256(file_path: str) -> str:
    '''Calculates the SHA-256 hash of a file, reading it in 8 KiB blocks.'''
    sha256 = hashlib.sha256()

    with open(file_path, "rb") as file:
        while chunk := file.read(8192):
            sha256.update(chunk)

    return sha256.hexdigest()


def find_free_port() -> int:
    '''Asks the operating system for a free local TCP port.'''
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start_tor(arguments) -> subprocess.Popen:
    '''Starts a Tor process whose output can be read as text.'''
    try:
        return subprocess.Popen(
            ["tor", *arguments],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
    except FileNotFoundError:
        raise RuntimeError("Tor is not installed or the 'tor' command is not available.")


def wait_for_tor_bootstrap(
    tor_process: subprocess.Popen,
    timeout_seconds: float = TOR_BOOTSTRAP_TIMEOUT_SECONDS,
):
    '''Waits for Tor to finish bootstrapping, printing its progress.

    Tor's output is read by a background thread that keeps draining it after
    the bootstrap, so Tor can never block on a full output pipe.
    '''
    if tor_process.stdout is None:
        raise RuntimeError("Cannot read Tor's output.")

    lines = queue.Queue()

    def read_output():
        for output_line in tor_process.stdout:
            lines.put(output_line)
        lines.put(None)  # Tor closed its output: the process has exited

    threading.Thread(target=read_output, daemon=True).start()

    deadline = time.monotonic() + timeout_seconds
    last_bootstrap_status = None

    while True:
        remaining = deadline - time.monotonic()

        if remaining <= 0:
            raise RuntimeError(
                f"Tor did not finish bootstrapping within "
                f"{timeout_seconds:g} seconds."
            )

        try:
            line = lines.get(timeout=remaining)
        except queue.Empty:
            continue

        if line is None:
            raise RuntimeError("Tor exited before completing the bootstrap.")

        if "Bootstrapped " not in line:
            continue

        bootstrap_status = line.split("Bootstrapped ", 1)[1].strip()

        if bootstrap_status != last_bootstrap_status:
            print(f"Tor: {bootstrap_status}")
            last_bootstrap_status = bootstrap_status

        if bootstrap_status.startswith("100%"):
            return


def stop_process(process):
    '''Terminates a child process, killing it if it does not exit in time.'''
    if process is None or process.poll() is not None:
        return

    process.terminate()

    try:
        process.wait(timeout=TOR_STOP_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def handle_termination_as_interrupt():
    '''Makes SIGTERM behave like CTRL+C, so cleanup code always runs.

    Without this, terminating the program (for example from the GUI) would
    skip the cleanup and leave Tor running and the Onion Service keys on disk.
    '''
    if threading.current_thread() is not threading.main_thread():
        return

    def raise_keyboard_interrupt(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, raise_keyboard_interrupt)
