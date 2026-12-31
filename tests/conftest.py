from __future__ import annotations

import socket

import pytest

from openai_agents_flashalpha import client as client_module

from .fakes import FakeFlashAlpha


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that tries to open a network connection."""

    def refuse(*args, **kwargs):
        raise AssertionError("tests must not use the network")

    real_connect = socket.socket.connect

    def loopback_only(sock, address, *args, **kwargs):
        # asyncio's event loop on Windows builds its internal socket pair by
        # connecting to the loopback address: allow that, refuse everything else.
        host = address[0] if isinstance(address, tuple) and address else None
        if host in ("127.0.0.1", "::1"):
            return real_connect(sock, address, *args, **kwargs)
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr(socket.socket, "connect", loopback_only)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> type[FakeFlashAlpha]:
    """Replace the flashalpha SDK client with the offline fake."""
    FakeFlashAlpha.instances = []
    FakeFlashAlpha.errors = {}
    monkeypatch.setattr(client_module, "FlashAlpha", FakeFlashAlpha)
    monkeypatch.delenv("FLASHALPHA_API_KEY", raising=False)
    return FakeFlashAlpha
