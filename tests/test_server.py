import hashlib

import pytest
from fastapi.testclient import TestClient

import server

TOKEN = "correct-token"


@pytest.fixture
def shared_file(tmp_path):
    path = tmp_path / "report.pdf"
    path.write_bytes(b"%PDF-1.7 test content")
    server.set_file(str(path), TOKEN, hashlib.sha256(path.read_bytes()).hexdigest())
    yield path
    server.set_file(None, None, None)


@pytest.fixture
def client():
    return TestClient(server.app)


def test_no_file_shared_returns_404(client):
    server.set_file(None, None, None)

    assert client.get(f"/info/{TOKEN}").status_code == 404


def test_info_returns_name_and_hash(client, shared_file):
    response = client.get(f"/info/{TOKEN}")

    assert response.status_code == 200
    assert response.json() == {
        "filename": "report.pdf",
        "sha256": hashlib.sha256(shared_file.read_bytes()).hexdigest(),
    }


@pytest.mark.parametrize("endpoint", ["/info/", "/download/"])
def test_wrong_token_is_rejected(client, shared_file, endpoint):
    assert client.get(endpoint + "wrong-token").status_code == 403


def test_wrong_token_cannot_complete(client, shared_file):
    assert client.post("/complete/wrong-token").status_code == 403
    assert not server.is_file_downloaded()


def test_download_returns_the_file(client, shared_file):
    response = client.get(f"/download/{TOKEN}")

    assert response.status_code == 200
    assert response.content == shared_file.read_bytes()


def test_file_is_gone_after_confirmed_download(client, shared_file):
    assert client.post(f"/complete/{TOKEN}").status_code == 200
    assert server.is_file_downloaded()

    assert client.get(f"/info/{TOKEN}").status_code == 410
    assert client.get(f"/download/{TOKEN}").status_code == 410
