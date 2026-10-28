import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import uvicorn

from server import app, set_file, is_file_downloaded
from utils import calculate_sha256, generate_token
DEFAULT_SHARING_TIMEOUT_MINUTES = 10


def start_server():
    '''Starts the FastAPI server exclusively on the local interface.'''
    uvicorn.run(app, host="127.0.0.1", port=8000)


def main(file_path: str = None, sharing_timeout_minutes: float = None):
    '''Temporarily shares a file via a Tor Onion Service.'''
    if file_path is None:
        if len(sys.argv) not in (2, 3):
            print("Uso: python sender.py <percorso_file> [timeout_minuti]")
            return

        file_path = sys.argv[1]

        if len(sys.argv) == 3:
            try:
                sharing_timeout_minutes = float(sys.argv[2])
            except ValueError:
                print("Errore: il timeout deve essere un numero espresso in minuti.")
                return

    if sharing_timeout_minutes is None:
        sharing_timeout_minutes = DEFAULT_SHARING_TIMEOUT_MINUTES

    try:
        sharing_timeout_minutes = float(sharing_timeout_minutes)
    except (TypeError, ValueError):
        print("Errore: il timeout deve essere un numero espresso in minuti.")
        return

    if sharing_timeout_minutes <= 0:
        print("Errore: il timeout deve essere maggiore di zero.")
        return

    if not os.path.isfile(file_path): #check if the path is exist
        print("Errore: il file specificato non esiste.")
        return

    token = generate_token()
    file_hash = calculate_sha256(file_path)

    set_file(file_path, token, file_hash) #function define in server.py

    server_thread = threading.Thread(
        target=start_server,
        daemon=True,
    )
    server_thread.start() #create a different thread for FastAPI

    time.sleep(1)

    # create a temporaney directory for store tor data
    temp_dir = tempfile.mkdtemp(prefix="temporary_file_sharing_")
    tor_process = None

    try:
        #create a data structure in teporaney folder
        tor_data_dir = os.path.join(temp_dir, "tor_data")
        hidden_service_dir = os.path.join(temp_dir, "hidden_service")
        torrc_path = os.path.join(temp_dir, "torrc") #contain a string that rappresent the path that contain the configuration tor file

        os.makedirs(hidden_service_dir, mode=0o700) #create directory onion service with Owner-only access permissions
        os.chmod(hidden_service_dir, 0o700)

        #create the tor configuration write in the file
        with open(torrc_path, "w", encoding="utf-8") as torrc:
            torrc.write("SocksPort 0\n")
            torrc.write(f"DataDirectory {tor_data_dir}\n")
            torrc.write(f"HiddenServiceDir {hidden_service_dir}\n")
            torrc.write("HiddenServiceVersion 3\n")
            torrc.write("HiddenServicePort 80 127.0.0.1:8000\n")

        print("Avvio Tor e creazione dell'Onion Service...")

        #start a new tor process using configuration file
        tor_process = subprocess.Popen(
            ["tor", "-f", torrc_path], # -f indicate to tor the use configuration file
            stdout=subprocess.PIPE, #python can read the output
            stderr=subprocess.STDOUT, #redirect error
            text=True, #return in text row instead of bytes
        )

        hostname_path = os.path.join(hidden_service_dir, "hostname")

        if tor_process.stdout is None:
            raise RuntimeError("Impossibile leggere l'output di Tor.")

        tor_ready = False
        last_bootstrap_status = None

        for line in tor_process.stdout:
            if "Bootstrapped " not in line: #search line with "Bootstrapped "
                continue

            bootstrap_status = line.split("Bootstrapped ", 1)[1].strip() #read the % of the load

            if bootstrap_status != last_bootstrap_status:
                print(f"Tor: {bootstrap_status}")
                last_bootstrap_status = bootstrap_status

            if bootstrap_status.startswith("100%"): #if had finish the load
                tor_ready = True
                break

        if not tor_ready: #security check
            raise RuntimeError(
                "Tor si è arrestato prima di completare il bootstrap."
            )

        if not os.path.isfile(hostname_path): #check if the file exsist
            raise RuntimeError(
                "Tor è pronto ma non è stato creato l'Onion Service."
            )

        with open(hostname_path, "r", encoding="utf-8") as hostname_file: #read only the .onion address
            onion_hostname = hostname_file.read().strip()

        #costruct the sharing string with the onion address and the token
        sharing_string = f"http://{onion_hostname}|{token}"

        print()
        print("Condivisione pronta")
        print(f"File: {file_path}")
        print(f"SHA-256: {file_hash}")
        print()
        print("Stringa di condivisione:")
        print(sharing_string)
        print()
        print(
            f"La condivisione terminerà dopo il primo download "
            f"o dopo {sharing_timeout_minutes:g} minuti."
        )
        print("Premi CTRL+C per interrompere manualmente.")
        sharing_timeout_seconds = sharing_timeout_minutes * 60
        sharing_start_time = time.time()

        while True: #It waits until the time runs out or the download completes.
            if is_file_downloaded():
                print("\nDownload completato: chiusura automatica della condivisione.")
                break

            if time.time() - sharing_start_time >= sharing_timeout_seconds:
                print(
                    f"\nTimeout di {sharing_timeout_minutes:g} minuti raggiunto: "
                    "chiusura della condivisione."
                )
                break

            time.sleep(0.5)

    except FileNotFoundError:
        print("Errore: Tor non è installato o il comando 'tor' non è disponibile.")

    except RuntimeError as error:
        print(f"Errore: {error}")

    except KeyboardInterrupt:
        print("\nCondivisione interrotta.")

    finally: #execute alwasy after try
        if tor_process is not None and tor_process.poll() is None: #If Tor has been started and is still running, close it.
            tor_process.terminate()

            try:
                tor_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                tor_process.kill() #if is open, kill it
                tor_process.wait()

        shutil.rmtree(temp_dir, ignore_errors=True) #recursively deletes the entire temporary directory.


if __name__ == "__main__":
    main()