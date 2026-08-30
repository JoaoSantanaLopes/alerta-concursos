"""
Municípios do IBGE.
Usado para identificar a região de um concurso a partir de um conjunto fechado
de nomes oficiais, em vez de uma lista de órgãos mantida à mão.
"""
import re
import unicodedata
import requests


URL = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/{uf}/municipios"


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento, hífen como espaço."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", sem_acento.replace("-", " ")).strip()


def carregar_municipios(uf: str) -> set[str]:
    """Nomes normalizados dos municípios da UF."""
    resp = requests.get(URL.format(uf=uf), timeout=30)
    resp.raise_for_status()
    return {normalizar(m["nome"]) for m in resp.json()}


def compilar_busca(municipios: set[str]) -> re.Pattern:
    """Padrão único com todos os municípios, do nome mais longo para o mais curto."""
    ordenados = sorted(municipios, key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(re.escape(m) for m in ordenados) + r")\b")


def encontrar(texto: str, padrao: re.Pattern) -> set[str]:
    """Municípios citados no texto."""
    return set(padrao.findall(normalizar(texto)))
