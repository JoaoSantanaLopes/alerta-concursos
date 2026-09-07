"""
Estados e municípios do IBGE.
Usado para identificar a região de um concurso a partir de um conjunto fechado
de nomes oficiais, em vez de uma lista de órgãos mantida à mão.
"""
import re
import unicodedata
from dataclasses import dataclass
import requests


URL_ESTADOS = "https://servicodados.ibge.gov.br/api/v1/localidades/estados"
URL_MUNICIPIOS = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/{uf}/municipios"


@dataclass(frozen=True)
class Estado:
    sigla: str
    nome: str                                   # "Minas Gerais"
    regiao: str                                 # "Sudeste"


def preparar(texto: str) -> str:
    """Sem acento, hífen como espaço, preservando a caixa."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", sem_acento.replace("-", " ")).strip()


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento, hífen como espaço."""
    return preparar(texto).lower()


def slug_regiao(nome: str) -> str:
    """'Centro-Oeste' vira 'centrooeste', que é como o PCI monta a URL."""
    return re.sub(r"[^a-z]", "", normalizar(nome))


def carregar_estados(siglas: list[str]) -> list[Estado]:
    """Estados do IBGE. Lista vazia devolve todos."""
    resp = requests.get(URL_ESTADOS, timeout=30)
    resp.raise_for_status()
    estados = {
        e["sigla"]: Estado(e["sigla"], e["nome"], e["regiao"]["nome"])
        for e in resp.json()
    }

    if not siglas:
        return sorted(estados.values(), key=lambda e: e.sigla)

    desconhecidas = [s for s in siglas if s not in estados]
    if desconhecidas:
        raise ValueError(
            f"UF desconhecida em regiao.ufs: {', '.join(desconhecidas)}. "
            f"Use as siglas oficiais: {', '.join(sorted(estados))}"
        )
    return [estados[s] for s in siglas]


def carregar_municipios(uf: str) -> set[str]:
    """Nomes normalizados dos municípios da UF."""
    resp = requests.get(URL_MUNICIPIOS.format(uf=uf), timeout=30)
    resp.raise_for_status()
    return {normalizar(m["nome"]) for m in resp.json()}


def compilar_busca(municipios: set[str]) -> re.Pattern:
    """Padrão único com todos os municípios, do nome mais longo para o mais curto."""
    ordenados = sorted(municipios, key=len, reverse=True)
    return re.compile(
        r"\b(" + "|".join(re.escape(m) for m in ordenados) + r")\b", re.IGNORECASE
    )


def encontrar(texto: str, padrao: re.Pattern) -> set[str]:
    """
    Municípios citados no texto. Casamento todo em minúsculas é descartado:
    'Datas' é município, 'datas' é palavra de edital.
    """
    return {
        m.group(0).lower()
        for m in padrao.finditer(preparar(texto))
        if not m.group(0).islower()
    }
