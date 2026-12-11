import socket

import pytest
import requests

import sender
from utils import find_free_port


def test_local_server_listens_only_on_localhost():
    port = find_free_port()
    server = sender.start_local_server(port)

    try:
        assert server.config.host == "127.0.0.1"
        response = requests.get(f"http://127.0.0.1:{port}/info/any-token", timeout=5)
        assert response.status_code in (403, 404)  # our FastAPI app answered
    finally:
        server.should_exit = True


def test_occupied_port_stops_the_sender_before_tor():
    '''If the port is taken, the Onion Service would expose another program.'''
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other_program:
        other_program.bind(("127.0.0.1", 0))
        other_program.listen()
        port = other_program.getsockname()[1]

        with pytest.raises(RuntimeError, match="could not listen"):
            sender.start_local_server(port)


def test_torrc_points_the_onion_service_at_the_server(tmp_path):
    torrc = tmp_path / "torrc"

    sender.write_torrc(str(torrc), "/data", "/hs", 54321)

    lines = torrc.read_text().splitlines()
    assert "HiddenServicePort 80 127.0.0.1:54321" in lines
    assert "HiddenServiceVersion 3" in lines
    assert "SocksPort 0" in lines


@pytest.mark.parametrize("value, expected", [("5", 5.0), (0.5, 0.5), ("10", 10.0)])
def test_valid_timeouts(value, expected):
    assert sender.validate_timeout(value) == expected


@pytest.mark.parametrize("value", ["0", "-3", "abc", None, "nan", "inf"])
def test_invalid_timeouts(value):
    with pytest.raises(ValueError):
        sender.validate_timeout(value)


def test_arguments_default_timeout():
    assert sender.parse_arguments(["sender.py", "file.txt"]) == (
        "file.txt",
        sender.DEFAULT_SHARING_TIMEOUT_MINUTES,
    )
    assert sender.parse_arguments(["sender.py", "file.txt", "3"]) == ("file.txt", "3")

    with pytest.raises(ValueError):
        sender.parse_arguments(["sender.py"])


def test_missing_file_is_reported(capsys, tmp_path):
    sender.main(str(tmp_path / "missing.txt"), 1)

    assert "does not exist" in capsys.readouterr().out
