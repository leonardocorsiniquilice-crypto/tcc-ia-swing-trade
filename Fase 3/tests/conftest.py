"""
Configuracao comum dos testes: NENHUM teste pode usar a rede.

Qualquer tentativa de conexao (Yahoo, Alpaca, Gemini...) vira erro na hora, com o nome do
endereco, para que um teste nunca dependa da internet nem fique lento esperando resposta.
"""
import socket

import pytest


class RedeBloqueada(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    def bloquear(*args, **kwargs):
        raise RedeBloqueada(f"teste tentou acessar a rede: {args[1:] or args}")

    monkeypatch.setattr(socket.socket, "connect", bloquear)
    monkeypatch.setattr(socket.socket, "connect_ex", bloquear)
    monkeypatch.setattr(socket, "create_connection", bloquear)
    monkeypatch.setattr(socket, "getaddrinfo", bloquear)
