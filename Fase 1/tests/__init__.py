"""
Testes da Fase 1 (unittest, que ja vem com o Python: nao precisa instalar nada).
Rodar:  rodar_testes.bat   (ou  python -m unittest discover -s tests -t . )

Ao carregar os testes, a REDE fica bloqueada: nenhum teste fala com a Alpaca ou o
Gemini de verdade, e nenhum teste usa chaves.
"""
import socket


def _sem_rede(*args, **kwargs):
    raise RuntimeError("rede bloqueada nos testes")


socket.socket.connect = _sem_rede
socket.socket.connect_ex = _sem_rede
socket.create_connection = _sem_rede
socket.getaddrinfo = _sem_rede
