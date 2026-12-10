"""The local server's address option, which the Docker image needs to be reachable from outside the container."""

import importlib.util
from pathlib import Path

SERVER = Path(__file__).resolve().parents[2] / "api" / "dev_server.py"


def load():
    spec = importlib.util.spec_from_file_location("dev_server", SERVER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_listens_on_this_computer_only_by_default():
    args = load().parse_args([])
    assert (args.host, args.port) == ("127.0.0.1", 7071)


def test_host_option_for_docker():
    args = load().parse_args(["--host", "0.0.0.0", "--sqlite", "/data/aura.db"])
    assert (args.host, args.sqlite) == ("0.0.0.0", "/data/aura.db")


def test_dockerfile_starts_the_server_on_every_address():
    text = (SERVER.parents[1] / "Dockerfile").read_text(encoding="utf-8")
    assert '"--host", "0.0.0.0"' in text and '"--sqlite", "/data/aura.db"' in text
