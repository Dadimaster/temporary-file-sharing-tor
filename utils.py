import secrets
import hashlib

def generate_token() -> str:
    '''Generates a secure random token to access the file.'''
    return secrets.token_urlsafe(16)

def calculate_sha256(file_path: str) -> str:
    '''Calculates the SHA-256 hash of a file.'''
    sha256 = hashlib.sha256() #create object

    with open(file_path, "rb") as file: #rb: read binary
        while chunk := file.read(8192): #read of block of 8KB, alla fine l'operatore restituisce falso, quando finiscono i byte
            sha256.update(chunk)
            
    return sha256.hexdigest()