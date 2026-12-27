"""Acesso aos sites e ao IBGE."""
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry


SESSAO = requests.Session()
SESSAO.headers["User-Agent"] = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
# Falha passageira não derruba a busca: tenta 3 vezes, com pausa entre elas.
SESSAO.mount("https://", HTTPAdapter(max_retries=Retry(
    total=2, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504], respect_retry_after_header=False,
)))


def baixar(url: str) -> bytes:
    resposta = SESSAO.get(url, timeout=(5, 15))
    resposta.raise_for_status()
    return resposta.content
