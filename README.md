# Temporary File Sharing through Tor

Applicazione Python per la condivisione temporanea di file tramite **Tor Onion Service**.
Il sender crea automaticamente un Onion Service temporaneo, genera un token di accesso casuale e calcola l'hash **SHA-256** del file. 
Il receiver utilizza la stringa di condivisione per collegarsi al servizio attraverso Tor, scaricare il file e verificarne l'integrità.
La condivisione termina automaticamente dopo la conferma di un download completato e verificato oppure allo scadere del timeout configurato. 
Il progetto può essere utilizzato sia tramite **interfaccia grafica Tkinter** sia da **riga di comando**.

## Funzionalità

- Onion Service temporaneo
- Token casuale per il controllo dell'accesso
- Download attraverso la rete Tor
- Download in streaming
- Verifica dell'integrità tramite SHA-256
- Conferma del download solo dopo la verifica dell'integrità
- Un solo download completato per sessione di condivisione
- Timeout configurabile
- Retry automatici in caso di problemi di connessione Tor
- Avvio e arresto automatico delle istanze Tor
- Selezione del file e della cartella di destinazione tramite GUI
- Barra grafica di avanzamento del download
- Copia della stringa di condivisione tramite pulsante **Copy**
- Interruzione manuale delle operazioni tramite pulsante **Termina**

## Struttura del progetto

```text
temporary_file_sharing/
├── gui.py              # interfaccia grafica per sender e receiver
├── sender.py           # gestisce la condivisione e l'Onion Service
├── receiver.py         # scarica e verifica il file
├── server.py           # server HTTP locale basato su FastAPI
├── utils.py            # generazione token e calcolo SHA-256
├── requirements.txt    # dipendenze Python
└── README.md
```

## Requisiti

Sono necessari:
- **Python 3** (testato con Python 3.14)
- **Tor**
- **Tcl/Tk** per l'interfaccia grafica

Le dipendenze Python del progetto sono definite in `requirements.txt`:
```text
fastapi
uvicorn
requests[socks]
```

### macOS

Con Homebrew è possibile installare Tor e il supporto Tcl/Tk per Python 3.14 con:

```bash
brew install tor
brew install python-tk@3.14
```

### Linux (Ubuntu/Debian)

Installare Tor, Python e il supporto Tkinter:

```bash
sudo apt update
sudo apt install tor python3 python3-venv python3-pip python3-tk
```

Per altre distribuzioni Linux, utilizzare il gestore pacchetti corrispondente.

### Windows

1. Installare **Python 3** dal sito ufficiale, assicurandosi che Tkinter sia incluso.
2. Scaricare il **Tor Expert Bundle** dal sito ufficiale del Tor Project ed estrarre i file.
3. Aggiungere al `PATH` di sistema la cartella contenente `tor.exe`.
4. Verificare l'installazione aprendo PowerShell:

```powershell
python --version
tor --version
```

Per creare e attivare l'ambiente virtuale su Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Installare le dipendenze Python:

```powershell
pip install -r requirements.txt
```

Se PowerShell impedisce l'attivazione dell'ambiente virtuale, utilizzare il Prompt dei comandi (`cmd`):

```cmd
.venv\Scripts\activate.bat
```

## Installazione

Creare un ambiente virtuale e attivarlo:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Installare le dipendenze Python:

```bash
pip install -r requirements.txt
```

## Utilizzo tramite interfaccia grafica

Avviare l'applicazione con:

```bash
python gui.py
```

L'interfaccia è divisa nelle sezioni **Send** e **Receive**.

### Send

1. Selezionare il file tramite **Browse**.
2. Impostare il tempo di scadenza della condivisione in minuti.
3. Premere **Start sharing**.
4. Attendere la creazione dell'Onion Service.
5. Copiare la stringa di condivisione tramite **Copy** e inviarla al destinatario.

Il pulsante **Stop sharing** permette di interrompere manualmente la condivisione.

### Receive

1. Incollare la stringa ricevuta nel campo **Sharing string**.
2. Selezionare la cartella di destinazione tramite **Browse**.
3. Premere **Download**.
4. Attendere il completamento del trasferimento e della verifica SHA-256.

La GUI mostra l'avanzamento del download tramite una barra grafica.
Il pulsante **Termina** permette di interrompere manualmente l'operazione.

## Utilizzo da riga di comando

L'interfaccia grafica è opzionale. Sender e receiver possono essere utilizzati direttamente dal terminale.

### Sender

Per condividere un file con il timeout predefinito di **10 minuti**:

```bash
python sender.py <file>
```

È possibile specificare un timeout diverso, espresso in minuti:

```bash
python sender.py prova.txt 5
```

### Receiver

Sul dispositivo destinatario:

```bash
python receiver.py '<stringa_condivisione>'
```

In caso di successo:

```text
File scaricato: downloads/prova.txt
SHA-256 atteso:    ...
SHA-256 calcolato: ...
Integrità verificata: OK
Download confermato al sender.
```