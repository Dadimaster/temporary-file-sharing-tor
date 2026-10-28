import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

import requests

from utils import calculate_sha256
REQUEST_TIMEOUT_SECONDS = 120
MAX_CONNECTION_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 5
DOWNLOAD_CHUNK_SIZE = 8192

def find_free_port() -> int:
    '''Finds a free local TCP port to use as the Tor SOCKS port.'''
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock: #create a temporaney socket ipv4 and tcp
        sock.bind(("127.0.0.1", 0)) #os assign a free port TCP
        return sock.getsockname()[1] #return local address associate


def wait_for_tor(tor_process: subprocess.Popen):
    '''Waits for Tor to complete its bootstrap while displaying the progress.'''

    if tor_process.stdout is None: #check if possible read output
        raise RuntimeError("Impossibile leggere l'output di Tor.")

    last_bootstrap_status = None

    for line in tor_process.stdout:
        if "Bootstrapped " not in line: #find row with this word
            continue

        bootstrap_status = line.split("Bootstrapped ", 1)[1].strip() #divide for read %

        if bootstrap_status != last_bootstrap_status: #show only when change the value of %
            print(f"Tor: {bootstrap_status}")
            last_bootstrap_status = bootstrap_status

        if bootstrap_status.startswith("100%"): #wait the 100% of load tor
            return

    raise RuntimeError(
        "Tor si è arrestato prima di completare il bootstrap."
    )

#take url, socks tor and if the request is in streaming
def request_with_retry(url: str, proxies: dict, stream: bool = False):
    '''Performs an HTTP request through Tor, retrying on connection errors.'''

    for attempt in range(1, MAX_CONNECTION_ATTEMPTS + 1): #in case of problme, try many times
        try:
            return requests.get( #execute a request
                url,
                proxies=proxies,
                timeout=REQUEST_TIMEOUT_SECONDS,
                stream=stream,
            )

        except requests.RequestException as error:
            if attempt == MAX_CONNECTION_ATTEMPTS: #after the last return the error
                raise

            print(
                f"Connessione Tor fallita "
                f"({attempt}/{MAX_CONNECTION_ATTEMPTS}): {error}"
            )
            print(
                f"Nuovo tentativo tra {RETRY_DELAY_SECONDS} secondi..."
            )

            time.sleep(RETRY_DELAY_SECONDS)

def main(sharing_string: str = None, destination_dir: str = "downloads"):
    '''Starts Tor, downloads the file through the Onion Service, and verifies its integrity.'''
    if sharing_string is None:
        if len(sys.argv) != 2:
            print("Uso: python receiver.py '<stringa_condivisione>'")
            return

        sharing_string = sys.argv[1]

    try:
        server_url, token = sharing_string.split("|", 1) #split url e token
    except ValueError:
        print("Errore: stringa di condivisione non valida.")
        return

    server_url = server_url.rstrip("/") #remove / in the end of the url
    token = token.strip()

    if not server_url or not token:
        print("Errore: stringa di condivisione non valida.")
        return

    if not server_url.startswith("http://"):
        print("Errore: l'indirizzo deve iniziare con http://.")
        return

    onion_hostname = server_url.removeprefix("http://")

    if not onion_hostname.endswith(".onion"):
        print("Errore: l'indirizzo deve essere un Onion Service (.onion).")
        return

    temp_dir = tempfile.mkdtemp(prefix="temporary_file_receiver_")
    tor_process = None #initially is not start

    try:
        socks_port = find_free_port() #call function for try free port
        tor_data_dir = os.path.join(temp_dir, "tor_data") #create a folder in the temp path

        print("Avvio Tor...")

        tor_process = subprocess.Popen( #start new process in os system
            [
                "tor",
                "--SocksPort",
                str(socks_port),
                "--DataDirectory", #specify the directory where tor store the operation data
                tor_data_dir,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        wait_for_tor(tor_process) #call function that wait the load

        tor_proxy = f"socks5h://127.0.0.1:{socks_port}" #costruct socks, the proxy resolve the hostname

        proxies = {
            "http": tor_proxy,
            "https": tor_proxy, #not use in the actual implementation, but is good for future
        }

        print("Tor pronto. Connessione all'Onion Service...")

        info_url = f"{server_url}/info/{token}" #create the structure for endpoint, ask info
        download_url = f"{server_url}/download/{token}"
        complete_url = f"{server_url}/complete/{token}"

        info_response = request_with_retry( #call function for request with retry
            info_url,
            proxies,
        )

        if info_response.status_code == 403:
            print("Errore: token non valido (HTTP 403).")
            return

        if info_response.status_code == 404:
            print("Errore: nessun file disponibile (HTTP 404).")
            return #end main

        if info_response.status_code == 410:
            print("Errore: file già scaricato o non più disponibile (HTTP 410).")
            return

        if info_response.status_code != 200: #general error
            print(
                f"Errore richiesta informazioni: "
                f"HTTP {info_response.status_code}"
            )
            return

        info = info_response.json() #translate json in dictionary
        file_name = os.path.basename(info["filename"])
        expected_hash = info["sha256"]
        os.makedirs(destination_dir, exist_ok=True)#if not exsist create a directory
        download_path = os.path.join(destination_dir, file_name) #costruct thr full path of the file

        download_completed = False

        for attempt in range(1, MAX_CONNECTION_ATTEMPTS + 1): #try more times
            try:
                download_response = requests.get( #try download with proxy
                    download_url,
                    proxies=proxies,
                    timeout=REQUEST_TIMEOUT_SECONDS,
                    stream=True,
                )

                if download_response.status_code == 403:
                    print("Errore: token non valido durante il download (HTTP 403).")
                    return

                if download_response.status_code == 404:
                    print("Errore: nessun file disponibile durante il download (HTTP 404).")
                    return

                if download_response.status_code == 410:
                    print("Errore: file già scaricato o non più disponibile (HTTP 410).")
                    return

                if download_response.status_code != 200:
                    print(
                        f"Errore durante il download: "
                        f"HTTP {download_response.status_code}"
                    )
                    return

                total_size = int(
                    download_response.headers.get("content-length", 0)
                ) #take the dimension of the file or set 0
                downloaded_size = 0
                bar_length = 40

                with open(download_path, "wb") as file: #open or create in write binary mode
                    for chunk in download_response.iter_content(
                            chunk_size=DOWNLOAD_CHUNK_SIZE
                    ): #can read chunk for chunk (8 KiB)
                        if chunk: #if the block have data
                            file.write(chunk)
                            downloaded_size += len(chunk)

                            if total_size > 0: #compute the % downloaded
                                progress = downloaded_size / total_size
                                filled_length = int(bar_length * progress) #number - show

                                bar = (
                                        "=" * filled_length
                                        + "-" * (bar_length - filled_length)
                                )

                                percentage = progress * 100

                                print(
                                    f"\rDownload: [{bar}] "
                                    f"{percentage:5.1f}%",
                                    end="",
                                    flush=True,
                                )

                if total_size > 0: #add row
                    print()

                download_completed = True
                break #exit for

            except requests.RequestException as error: #if there is error
                if os.path.exists(download_path):
                    os.remove(download_path) #remove the file

                if attempt == MAX_CONNECTION_ATTEMPTS:
                    print(
                        f"Download fallito dopo "
                        f"{MAX_CONNECTION_ATTEMPTS} tentativi: {error}"
                    )
                    return

                print(
                    f"Download interrotto "
                    f"({attempt}/{MAX_CONNECTION_ATTEMPTS}): {error}"
                )
                print(
                    f"Nuovo tentativo tra "
                    f"{RETRY_DELAY_SECONDS} secondi..."
                )

                time.sleep(RETRY_DELAY_SECONDS)

        if not download_completed: #if the download is not completed, end
            return

        downloaded_hash = calculate_sha256(download_path) #compute hash

        print(f"File scaricato: {download_path}")
        print(f"SHA-256 atteso:    {expected_hash}")
        print(f"SHA-256 calcolato: {downloaded_hash}")

        if downloaded_hash == expected_hash:
            print("Integrità verificata: OK")

            complete_response = requests.post( #execute post for comunicate the correspond of hash
                complete_url,
                proxies=proxies,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )

            if complete_response.status_code == 200:
                print("Download confermato al sender.")
            else:
                print( #downloaded but not confirm
                    f"Errore durante la conferma del download: "
                    f"HTTP {complete_response.status_code}"
                )

        else:
            print("Integrità verificata: FALLITA") #case different hash
            os.remove(download_path)
            print("Il file non integro è stato eliminato.")

    except FileNotFoundError:
        print("Errore: Tor non è installato o il comando 'tor' non è disponibile.")

    except RuntimeError as error: #show error generate (ex: in wait_for_tor())
        print(f"Errore: {error}")

    except requests.RequestException as error: #error of request library
        print(f"Errore di connessione: {error}")

    except KeyboardInterrupt: #manage CTRL+c
        print("\nRicezione interrotta.")

    finally: #execute independently by try
        if tor_process is not None and tor_process.poll() is None: #if tor start and in execution
            tor_process.terminate() #call the termination

            try:
                tor_process.wait(timeout=5)
            except subprocess.TimeoutExpired: #if not terminate
                tor_process.kill()
                tor_process.wait()

        shutil.rmtree(temp_dir, ignore_errors=True) #remove temporary data


if __name__ == "__main__":
    main()