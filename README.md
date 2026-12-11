# Temporary File Sharing through Tor

[![Tests](https://github.com/Dadimaster/temporary-file-sharing-tor/actions/workflows/tests.yml/badge.svg)](https://github.com/Dadimaster/temporary-file-sharing-tor/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Tor](https://img.shields.io/badge/Tor-v3%20Onion%20Service-7D4698?logo=torproject&logoColor=white)

Share a single file with one person through a **temporary Tor v3 Onion Service**, without uploading it to a cloud service and without revealing your IP address.

The sender publishes the file on a short-lived `.onion` address protected by a random token. The receiver downloads it through Tor, checks its **SHA-256** digest, and confirms the download. The service then shuts down by itself.

> Course project for the MSc in Computer Engineering, Cybersecurity and Artificial Intelligence, University of Cagliari. The accompanying paper describes the design and a packet-capture analysis of the traffic.

| Send | Receive |
| --- | --- |
| ![Sender tab](docs/images/gui-send.png) | ![Receiver tab](docs/images/gui-receive.png) |

## How it works

```mermaid
sequenceDiagram
    participant R as Receiver (Tor client)
    participant T as Tor network
    participant S as Sender (FastAPI on 127.0.0.1)
    Note over S: hash file (SHA-256), create token,<br/>start server, publish v3 Onion Service
    S-->>R: sharing string (onion address + token), sent out of band
    R->>T: GET /info/{token}
    T->>S: relayed
    S-->>R: file name + SHA-256
    R->>T: GET /download/{token}
    T->>S: relayed
    S-->>R: file bytes (streamed)
    Note over R: compute SHA-256, compare
    R->>T: POST /complete/{token} (only if digests match)
    T->>S: relayed
    Note over S: stop Tor, delete keys and temporary data
```

1. **Sender**: computes the file's SHA-256, generates a 128-bit random token, starts a FastAPI server bound to `127.0.0.1` on a free port, and launches a dedicated Tor process that publishes it as a v3 Onion Service.
2. **Sharing string**: `http://<56-char-address>.onion|<token>`, sent to the receiver through a channel of your choice.
3. **Receiver**: starts its own Tor process, connects through its SOCKS proxy (`socks5h`, so the `.onion` name never touches the local DNS), streams the file to disk and verifies the digest.
4. **Shutdown**: after a verified download, or when the timeout expires, the sender stops Tor and deletes the temporary directory that holds the Onion Service private key.

## Security design

| Mechanism | What it gives you |
| --- | --- |
| Tor v3 Onion Service | The sender's IP address is never exposed, and no port is opened to the Internet: the server only listens on `127.0.0.1`. |
| Random bearer token (`secrets.token_urlsafe(16)`) | Only whoever has the sharing string can read metadata, download or confirm. Compared in constant time. |
| SHA-256 verification | Corrupted or incomplete downloads are deleted. The file only gets its final name once the digest matches. |
| Single session | After a confirmed download every request gets `410 Gone`; the Onion Service is then taken down. |
| Ephemeral keys | The Onion Service keys live in a temporary directory deleted on every exit path, CTRL+C and SIGTERM included. |
| Untrusted sender input | The receiver strips paths from the file name (`../../.bashrc` becomes `.bashrc`), never overwrites existing files, and only accepts valid v3 `.onion` addresses. |

**Threat model and limits.** Both endpoints and their Tor installations are trusted. The token is a bearer secret: anyone who obtains the sharing string can download the file, so send it over a channel you trust. The completion request is an assertion from the receiver, not a cryptographic proof of receipt. The SHA-256 check guarantees the file matches what the sender advertised; it does not make a malicious sender's file safe.

### Improvements after the paper

While validating the project for publication, these issues were found and fixed, each with a regression test:

- **Exposure of another local service.** The sender used the fixed port 8000. If another program already listened there, the server failed silently and Tor published *that program* on the `.onion` address. The server now binds a free port and Tor only starts once the server is confirmed to be listening.
- **Cleanup on stop.** The GUI's *Stop sharing* button sent SIGTERM, which skipped the cleanup: Tor kept running and the Onion Service key stayed on disk. SIGTERM now runs the same cleanup as CTRL+C, and closing the window stops running transfers.
- **Receiver robustness.** Sanitised file names, no overwriting of existing files, `.part` download files, v3 address validation, and disk errors reported instead of crashing.
- **Tor process handling.** Tor's output is drained for the whole session, so it can never block on a full pipe, and the bootstrap has a timeout.
- **Secret leakage.** Uvicorn access logs, which printed the token, are silenced.
- **GUI layout.** The progress bar was drawn over the output box.

## Requirements

- Python 3.11 or newer
- [Tor](https://www.torproject.org/) available as the `tor` command
- Tkinter, only for the GUI

| OS | Install Tor and Tkinter |
| --- | --- |
| macOS (Homebrew) | `brew install tor python-tk` |
| Ubuntu / Debian | `sudo apt install tor python3-venv python3-tk` |
| Windows | Install Python from python.org (Tkinter included), download the *Tor Expert Bundle* and add the folder containing `tor.exe` to `PATH`. |

## Installation

```bash
git clone https://github.com/Dadimaster/temporary-file-sharing-tor.git
cd temporary-file-sharing-tor
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Usage

### Graphical interface

```bash
python gui.py
```

- **Send**: choose a file, set the expiration time in minutes, press *Start sharing*, then *Copy* the sharing string and send it to the receiver.
- **Receive**: paste the sharing string, choose the destination folder and press *Download*. The progress bar and the SHA-256 check are shown in the window.

### Command line

```bash
# Sender: share a file for 10 minutes (default) or for a custom time
python sender.py report.pdf
python sender.py report.pdf 5

# Receiver: the file is saved in ./downloads
python receiver.py 'http://<onion-address>.onion|<token>'
```

```text
Expected SHA-256:   0c2847142fcd60c695a5a84067d4f4f80d3d1933424646bbf5f21824a5356153
Calculated SHA-256: 0c2847142fcd60c695a5a84067d4f4f80d3d1933424646bbf5f21824a5356153
Integrity verified: OK
File downloaded: downloads/report.pdf
Download confirmed to the sender.
```

## Testing

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The 52 automated tests cover hashing and tokens, Tor bootstrap handling, the FastAPI endpoints, input validation, and complete transfers between a real local sender server and the receiver (verified download, refused second download, wrong token, corrupted file). They run on every push with GitHub Actions.

The full flow was also validated through the real Tor network on macOS with Tor 0.4.9: a 2 MB file was published, downloaded through the Onion Service and verified, after which no Tor process or temporary directory was left behind.

## Project structure

```text
├── gui.py               # Tkinter interface for sender and receiver
├── sender.py            # local server, Tor Onion Service, session lifetime
├── receiver.py          # Tor client, download, integrity check
├── server.py            # FastAPI endpoints: /info, /download, /complete
├── utils.py             # token, SHA-256, free port, Tor process helpers
├── tests/               # pytest suite
└── docs/                # paper and screenshots
```

## Paper

*Design and Implementation of a Temporary File Sharing System Using TOR Onion Services*, D. Carta and D. Mastromatteo, University of Cagliari: [English](docs/Temporary_File_Sharing_Tor_Paper_Eng.pdf) · [Italiano](docs/Temporary_File_Sharing_Tor_Paper_ita.pdf)

## Authors

- **Davide Mastromatteo**, [@Dadimaster](https://github.com/Dadimaster)
- **Diego Carta**, [@Die08](https://github.com/Die08)

## License

Released under the [MIT License](LICENSE).
