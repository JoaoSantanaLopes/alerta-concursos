"""
Municípios do IBGE.
Usado para identificar a região de um concurso a partir de um conjunto fechado
de nomes oficiais, em vez de uma lista de órgãos mantida à mão.
"""
import json
import re
import unicodedata
from pathlib import Path
import requests


URL = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/{uf}/municipios"


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento, hífen como espaço."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", sem_acento.replace("-", " ")).strip()


def carregar_municipios(uf: str, cache_dir: str = "output") -> set[str]:
    """
    Nomes normalizados dos municípios da UF.
    Grava uma cópia em disco a cada sucesso e recorre a ela se o IBGE falhar.
    """
    arquivo = Path(cache_dir) / f"municipios_{uf}.json"
    try:
        resp = requests.get(URL.format(uf=uf), timeout=30)
        resp.raise_for_status()
        nomes = sorted({normalizar(m["nome"]) for m in resp.json()})
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(nomes, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        if not arquivo.exists():
            raise RuntimeError(f"IBGE indisponível e sem cache em {arquivo}: {e}")
        print(f"  ⚠️ IBGE indisponível ({e}), usando cache local.")
        nomes = json.loads(arquivo.read_text(encoding="utf-8"))

    return set(nomes)


def compilar_busca(municipios: set[str]) -> re.Pattern:
    """Padrão único com todos os municípios, do nome mais longo para o mais curto."""
    ordenados = sorted(municipios, key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(re.escape(m) for m in ordenados) + r")\b")


def encontrar(texto: str, padrao: re.Pattern) -> set[str]:
    """Municípios citados no texto."""
    return set(padrao.findall(normalizar(texto)))
