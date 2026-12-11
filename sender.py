import os
import shutil
import sys
import tempfile
import threading
import time

import uvicorn

from server import app, set_file, is_file_downloaded
from utils import (
    calculate_sha256,
    find_free_port,
    generate_token,
    handle_termination_as_interrupt,
    start_tor,
    stop_process,
    wait_for_tor_bootstrap,
)

DEFAULT_SHARING_TIMEOUT_MINUTES = 10
SERVER_START_TIMEOUT_SECONDS = 10


def start_local_server(port: int) -> uvicorn.Server:
    '''Starts the FastAPI server on 127.0.0.1 only and waits until it listens.

    Tor must never be started before this succeeds: if the port were taken by
    another program, the Onion Service would expose that program instead.
    '''
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",  # access logs would print the secret token
    )
    server = uvicorn.Server(config)

    def run_server():
        try:
            server.run()
        except SystemExit:
            pass  # uvicorn exits this way when it cannot bind the port

    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()

    deadline = time.monotonic() + SERVER_START_TIMEOUT_SECONDS

    while not server.started:
        if not server_thread.is_alive():
            raise RuntimeError(f"The local server could not listen on port {port}.")

        if time.monotonic() > deadline:
            server.should_exit = True
            raise RuntimeError("The local server did not start in time.")

        time.sleep(0.05)

    return server


def write_torrc(torrc_path: str, tor_data_dir: str, hidden_service_dir: str, port: int):
    '''Writes the Tor configuration for a temporary v3 Onion Service.'''
    with open(torrc_path, "w", encoding="utf-8") as torrc:
        torrc.write("SocksPort 0\n")  # the sender only publishes, it never connects out
        torrc.write(f"DataDirectory {tor_data_dir}\n")
        torrc.write(f"HiddenServiceDir {hidden_service_dir}\n")
        torrc.write("HiddenServiceVersion 3\n")
        torrc.write(f"HiddenServicePort 80 127.0.0.1:{port}\n")


def parse_arguments(argv):
    '''Reads the file path and the optional timeout from the command line.'''
    if len(argv) not in (2, 3):
        raise ValueError("Usage: python sender.py <file_path> [timeout_minutes]")

    timeout = argv[2] if len(argv) == 3 else DEFAULT_SHARING_TIMEOUT_MINUTES
    return argv[1], timeout


def validate_timeout(sharing_timeout_minutes) -> float:
    '''Converts the timeout to minutes and checks that it is positive.'''
    try:
        minutes = float(sharing_timeout_minutes)
    except (TypeError, ValueError):
        raise ValueError("The timeout must be a number of minutes.")

    if not minutes > 0 or minutes == float("inf"):
        raise ValueError("The timeout must be a positive number of minutes.")

    return minutes


def main(file_path: str = None, sharing_timeout_minutes: float = None):
    '''Temporarily shares a file via a Tor Onion Service.'''
    handle_termination_as_interrupt()

    try:
        if file_path is None:
            file_path, sharing_timeout_minutes = parse_arguments(sys.argv)

        if sharing_timeout_minutes is None:
            sharing_timeout_minutes = DEFAULT_SHARING_TIMEOUT_MINUTES

        sharing_timeout_minutes = validate_timeout(sharing_timeout_minutes)
    except ValueError as error:
        print(f"Error: {error}")
        return

    if not os.path.isfile(file_path):
        print("Error: the specified file does not exist.")
        return

    token = generate_token()
    file_hash = calculate_sha256(file_path)
    set_file(file_path, token, file_hash)

    # Tor's data, including the Onion Service private key, lives in a
    # temporary directory that is always deleted at the end
    temp_dir = tempfile.mkdtemp(prefix="temporary_file_sharing_")
    tor_process = None
    server = None

    try:
        port = find_free_port()
        server = start_local_server(port)

        tor_data_dir = os.path.join(temp_dir, "tor_data")
        hidden_service_dir = os.path.join(temp_dir, "hidden_service")
        torrc_path = os.path.join(temp_dir, "torrc")

        # Tor refuses to use an Onion Service directory others can read
        os.makedirs(hidden_service_dir, mode=0o700)
        os.chmod(hidden_service_dir, 0o700)
        write_torrc(torrc_path, tor_data_dir, hidden_service_dir, port)

        print("Starting Tor and creating the Onion Service...")

        tor_process = start_tor(["-f", torrc_path])
        wait_for_tor_bootstrap(tor_process)

        hostname_path = os.path.join(hidden_service_dir, "hostname")

        if not os.path.isfile(hostname_path):
            raise RuntimeError("Tor is ready but the Onion Service was not created.")

        with open(hostname_path, "r", encoding="utf-8") as hostname_file:
            onion_hostname = hostname_file.read().strip()

        sharing_string = f"http://{onion_hostname}|{token}"

        print()
        print("Sharing ready")
        print(f"File: {file_path}")
        print(f"SHA-256: {file_hash}")
        print()
        print("Sharing string:")
        print(sharing_string)
        print()
        print(
            f"Sharing ends after the first verified download "
            f"or after {sharing_timeout_minutes:g} minutes."
        )
        print("Press CTRL+C to stop it manually.")

        sharing_deadline = time.monotonic() + sharing_timeout_minutes * 60

        while True:
            if is_file_downloaded():
                print("\nDownload completed: closing the sharing session.")
                break

            if time.monotonic() >= sharing_deadline:
                print(
                    f"\nTimeout of {sharing_timeout_minutes:g} minutes reached: "
                    "closing the sharing session."
                )
                break

            if tor_process.poll() is not None:
                raise RuntimeError("Tor stopped unexpectedly.")

            time.sleep(0.5)

    except (RuntimeError, OSError) as error:
        print(f"Error: {error}")

    except KeyboardInterrupt:
        print("\nSharing interrupted.")

    finally:
        stop_process(tor_process)

        if server is not None:
            server.should_exit = True

        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
