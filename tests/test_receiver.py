import hashlib
import os

import pytest

import receiver
import sender
import server
from utils import find_free_port

ONION = "http://" + "a" * 56 + ".onion"


def test_parse_valid_sharing_string():
    assert receiver.parse_sharing_string(f" {ONION}/|token123 \n") == (ONION, "token123")


def test_token_may_contain_separator():
    assert receiver.parse_sharing_string(f"{ONION}|abc|def") == (ONION, "abc|def")


@pytest.mark.parametrize(
    "sharing_string",
    [
        "no-separator",
        f"{ONION}|",
        "|token",
        "https://" + "a" * 56 + ".onion|token",
        "http://example.com|token",
        "http://short.onion|token",
        "http://" + "a" * 56 + ".onion.evil.com|token",
    ],
)
def test_invalid_sharing_strings(sharing_string):
    with pytest.raises(ValueError):
        receiver.parse_sharing_string(sharing_string)


@pytest.mark.parametrize(
    "name, expected",
    [
        ("report.pdf", "report.pdf"),
        ("../../.bashrc", ".bashrc"),
        ("/etc/passwd", "passwd"),
        ("..\\..\\evil.exe", "evil.exe"),
        ("..", "downloaded_file"),
        ("", "downloaded_file"),
        (None, "None"),
    ],
)
def test_file_name_from_sender_is_sanitised(name, expected):
    assert receiver.safe_file_name(name) == expected


def test_existing_files_are_not_overwritten(tmp_path):
    (tmp_path / "a.txt").write_text("old")
    (tmp_path / "a (1).txt").write_text("old")

    assert receiver.unique_path(str(tmp_path / "a.txt")) == str(tmp_path / "a (2).txt")
    assert receiver.unique_path(str(tmp_path / "b.txt")) == str(tmp_path / "b.txt")


@pytest.fixture
def running_sender(tmp_path):
    '''A real sender server on localhost, as Tor would reach it.'''
    shared = tmp_path / "shared" / "photo.jpg"
    shared.parent.mkdir()
    shared.write_bytes(os.urandom(200_000))

    server.set_file(str(shared), "secret", hashlib.sha256(shared.read_bytes()).hexdigest())
    port = find_free_port()
    http_server = sender.start_local_server(port)

    yield f"http://127.0.0.1:{port}", shared

    http_server.should_exit = True
    server.set_file(None, None, None)


def test_full_transfer_is_verified_and_confirmed(running_sender, tmp_path):
    url, shared = running_sender
    destination = tmp_path / "downloads"

    path = receiver.download_and_verify(url, "secret", str(destination), proxies={})

    assert open(path, "rb").read() == shared.read_bytes()
    assert os.listdir(destination) == ["photo.jpg"]  # no ".part" left behind
    assert server.is_file_downloaded()


def test_second_download_is_refused(running_sender, tmp_path):
    url, _ = running_sender
    receiver.download_and_verify(url, "secret", str(tmp_path / "d1"), proxies={})

    with pytest.raises(receiver.TransferError, match="410"):
        receiver.download_and_verify(url, "secret", str(tmp_path / "d2"), proxies={})


def test_wrong_token_is_reported(running_sender, tmp_path):
    url, _ = running_sender

    with pytest.raises(receiver.TransferError, match="403"):
        receiver.download_and_verify(url, "wrong", str(tmp_path / "d"), proxies={})


def test_corrupted_file_is_deleted_and_not_confirmed(running_sender, tmp_path):
    url, shared = running_sender
    server.file_hash = "0" * 64  # the hash no longer matches the content
    destination = tmp_path / "downloads"

    with pytest.raises(receiver.TransferError, match="integrity check FAILED"):
        receiver.download_and_verify(url, "secret", str(destination), proxies={})

    assert os.listdir(destination) == []
    assert not server.is_file_downloaded()


def test_invalid_sharing_string_never_starts_tor(capsys, monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("Tor must not be started")

    monkeypatch.setattr(receiver, "start_tor", fail)
    receiver.main("http://example.com|token")

    assert "v3 Onion Service" in capsys.readouterr().out
