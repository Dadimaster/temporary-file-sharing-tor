import os
import secrets

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

app = FastAPI()

file_path = None
file_downloaded = False
access_token = None
file_hash = None


def set_file(path: str, token: str, sha256: str):
    '''Sets the file to share, the access token, and its SHA-256 hash.'''
    global file_path, access_token, file_hash, file_downloaded
    file_path = path
    access_token = token
    file_hash = sha256
    file_downloaded = False


def is_file_downloaded() -> bool:
    '''Returns True when the file download has been completed and confirmed.'''
    return file_downloaded


def check_token(token: str):
    '''Checks that the file is available and the access token is valid.'''
    if file_path is None or access_token is None:
        raise HTTPException(status_code=404, detail="No file available")

    # Constant-time comparison, so response timing reveals nothing about the token
    if not secrets.compare_digest(token.encode(), access_token.encode()):
        raise HTTPException(status_code=403, detail="Invalid token")

    if file_downloaded:
        raise HTTPException(status_code=410, detail="File already downloaded")


@app.get("/info/{token}")
def get_file_info(token: str):
    '''Returns the name and SHA-256 hash of the shared file.'''
    check_token(token)

    return {
        "filename": os.path.basename(file_path),
        "sha256": file_hash,
    }


@app.get("/download/{token}")
def download_file(token: str):
    '''Returns the file if the access token is valid.'''
    check_token(token)

    return FileResponse(
        file_path,
        filename=os.path.basename(file_path),
    )


@app.post("/complete/{token}")
def complete_download(token: str):
    '''Confirms that the receiver successfully downloaded and verified the file.'''
    global file_downloaded
    check_token(token)
    file_downloaded = True

    return {"status": "completed"}
