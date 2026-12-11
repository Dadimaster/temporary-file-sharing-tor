import os
import re
import shutil
import sys
import tempfile
import time

import requests

from utils import (
    calculate_sha256,
    find_free_port,
    handle_termination_as_interrupt,
    start_tor,
    stop_process,
    wait_for_tor_bootstrap,
)

REQUEST_TIMEOUT_SECONDS = 120
MAX_CONNECTION_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 5
DOWNLOAD_CHUNK_SIZE = 8192
PROGRESS_BAR_LENGTH = 40

# A v3 Onion Service address: 56 base32 characters followed by ".onion"
ONION_V3_HOSTNAME = re.compile(r"^[a-z2-7]{56}\.onion$")

HTTP_ERRORS = {
    403: "invalid token (HTTP 403).",
    404: "no file available (HTTP 404).",
    410: "file already downloaded or no longer available (HTTP 410).",
}


class TransferError(Exception):
    '''A download that cannot continue, with a message for the user.'''


def parse_sharing_string(sharing_string: str):
    '''Splits a sharing string into the Onion Service URL and the token.'''
    try:
        server_url, token = sharing_string.strip().split("|", 1)
    except ValueError:
        raise ValueError("invalid sharing string.")

    server_url = server_url.strip().rstrip("/")
    token = token.strip()

    if not server_url or not token:
        raise ValueError("invalid sharing string.")

    if not server_url.startswith("http://"):
        raise ValueError("the address must start with http://.")

    onion_hostname = server_url.removeprefix("http://")

    if not ONION_V3_HOSTNAME.match(onion_hostname):
        raise ValueError("the address must be a v3 Onion Service (.onion).")

    return server_url, token


def safe_file_name(name) -> str:
    '''Reduces the name sent by the sender to a plain file name.

    The sender is not trusted: a name such as "../../.bashrc" must not let it
    write outside the destination directory.
    '''
    name = os.path.basename(str(name).replace("\\", "/")).strip()

    if name in ("", ".", ".."):
        return "downloaded_file"

    return name


def unique_path(path: str) -> str:
    '''Returns a path that does not exist yet, so no file is overwritten.'''
    if not os.path.exists(path):
        return path

    base, extension = os.path.splitext(path)
    counter = 1

    while os.path.exists(f"{base} ({counter}){extension}"):
        counter += 1

    return f"{base} ({counter}){extension}"


def request_with_retry(method: str, url: str, proxies: dict, stream: bool = False):
    '''Performs an HTTP request through Tor, retrying on connection errors.'''
    for attempt in range(1, MAX_CONNECTION_ATTEMPTS + 1):
        try:
            return requests.request(
                method,
                url,
                proxies=proxies,
                timeout=REQUEST_TIMEOUT_SECONDS,
                stream=stream,
            )

        except requests.RequestException as error:
            if attempt == MAX_CONNECTION_ATTEMPTS:
                raise

            print(f"Tor connection failed ({attempt}/{MAX_CONNECTION_ATTEMPTS}): {error}")
            print(f"Retrying in {RETRY_DELAY_SECONDS} seconds...")
            time.sleep(RETRY_DELAY_SECONDS)


def check_response(response, action: str):
    '''Raises a TransferError with a readable message for a failed response.'''
    if response.status_code == 200:
        return

    message = HTTP_ERRORS.get(response.status_code, f"HTTP {response.status_code}.")
    raise TransferError(f"{action}: {message}")


def print_progress(downloaded_size: int, total_size: int):
    '''Prints a terminal progress bar, which the GUI also reads.'''
    progress = downloaded_size / total_size
    filled_length = int(PROGRESS_BAR_LENGTH * progress)
    bar = "=" * filled_length + "-" * (PROGRESS_BAR_LENGTH - filled_length)
    print(f"\rDownload: [{bar}] {progress * 100:5.1f}%", end="", flush=True)


def stream_to_file(download_url: str, proxies: dict, part_path: str):
    '''Downloads the file in chunks, retrying the whole transfer on errors.'''
    for attempt in range(1, MAX_CONNECTION_ATTEMPTS + 1):
        try:
            response = requests.get(
                download_url,
                proxies=proxies,
                timeout=REQUEST_TIMEOUT_SECONDS,
                stream=True,
            )
            check_response(response, "Download failed")

            total_size = int(response.headers.get("content-length", 0))
            downloaded_size = 0

            with open(part_path, "wb") as file:
                for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
                    if chunk:
                        file.write(chunk)
                        downloaded_size += len(chunk)

                        if total_size > 0:
                            print_progress(downloaded_size, total_size)

            if total_size > 0:
                print()

            return

        except requests.RequestException as error:
            if os.path.exists(part_path):
                os.remove(part_path)

            if attempt == MAX_CONNECTION_ATTEMPTS:
                raise TransferError(
                    f"download failed after {MAX_CONNECTION_ATTEMPTS} attempts: {error}"
                )

            print(f"Download interrupted ({attempt}/{MAX_CONNECTION_ATTEMPTS}): {error}")
            print(f"Retrying in {RETRY_DELAY_SECONDS} seconds...")
            time.sleep(RETRY_DELAY_SECONDS)


def download_and_verify(server_url: str, token: str, destination_dir: str, proxies: dict) -> str:
    '''Downloads the shared file, verifies its SHA-256 hash and confirms it.

    The file is written to a ".part" file and only gets its final name once
    the hash matches, so a corrupted download never looks like a good one.
    Returns the path of the verified file.
    '''
    info_response = request_with_retry("GET", f"{server_url}/info/{token}", proxies)
    check_response(info_response, "Could not get the file information")

    try:
        info = info_response.json()
        file_name = safe_file_name(info["filename"])
        expected_hash = str(info["sha256"]).lower()
    except (ValueError, KeyError, TypeError):
        raise TransferError("the sender returned invalid file information.")

    os.makedirs(destination_dir, exist_ok=True)
    download_path = unique_path(os.path.join(destination_dir, file_name))
    part_path = download_path + ".part"

    try:
        stream_to_file(f"{server_url}/download/{token}", proxies, part_path)
        downloaded_hash = calculate_sha256(part_path)

        print(f"Expected SHA-256:   {expected_hash}")
        print(f"Calculated SHA-256: {downloaded_hash}")

        if downloaded_hash != expected_hash:
            raise TransferError(
                "integrity check FAILED: the corrupted file has been deleted."
            )

        os.replace(part_path, download_path)
    finally:
        if os.path.exists(part_path):
            os.remove(part_path)

    print("Integrity verified: OK")
    print(f"File downloaded: {download_path}")

    complete_response = request_with_retry("POST", f"{server_url}/complete/{token}", proxies)
    check_response(complete_response, "The download could not be confirmed to the sender")
    print("Download confirmed to the sender.")

    return download_path


def main(sharing_string: str = None, destination_dir: str = "downloads"):
    '''Starts Tor, downloads the file through the Onion Service, and verifies its integrity.'''
    handle_termination_as_interrupt()

    if sharing_string is None:
        if len(sys.argv) != 2:
            print("Usage: python receiver.py '<sharing_string>'")
            return

        sharing_string = sys.argv[1]

    try:
        server_url, token = parse_sharing_string(sharing_string)
    except ValueError as error:
        print(f"Error: {error}")
        return

    temp_dir = tempfile.mkdtemp(prefix="temporary_file_receiver_")
    tor_process = None

    try:
        socks_port = find_free_port()

        print("Starting Tor...")

        tor_process = start_tor([
            "--SocksPort", str(socks_port),
            "--DataDirectory", os.path.join(temp_dir, "tor_data"),
        ])

        wait_for_tor_bootstrap(tor_process)

        # socks5h: the .onion name is resolved by Tor, never by the local DNS
        tor_proxy = f"socks5h://127.0.0.1:{socks_port}"
        proxies = {"http": tor_proxy, "https": tor_proxy}

        print("Tor ready. Connecting to the Onion Service...")
        download_and_verify(server_url, token, destination_dir, proxies)

    except (RuntimeError, TransferError) as error:
        print(f"Error: {error}")

    except requests.RequestException as error:
        print(f"Connection error: {error}")

    except OSError as error:
        print(f"File error: {error}")

    except KeyboardInterrupt:
        print("\nDownload interrupted.")

    finally:
        stop_process(tor_process)
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
