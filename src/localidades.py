"""Estados e municípios do IBGE, usados para identificar a região de um concurso."""
import json
import re
import unicodedata
from collections import defaultdict
from difflib import get_close_matches
from functools import lru_cache
from rede import baixar


URL = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios?view=nivelado"
UFS = "AC|AL|AM|AP|BA|CE|DF|ES|GO|MA|MG|MS|MT|PA|PB|PE|PI|PR|RJ|RN|RO|RR|RS|SC|SE|SP|TO"


@lru_cache
def carregar_cidades() -> dict[str, dict]:
    """Todas as cidades do país, com nomes como 'Betim - MG'."""
    return {f"{m['municipio-nome']} - {m['UF-sigla']}": m
            for m in json.loads(baixar(URL))}


def carregar_estados() -> dict[str, dict]:
    return {m["UF-sigla"]: {"sigla": m["UF-sigla"], "nome": m["UF-nome"], "regiao": m["regiao-nome"]}
            for m in carregar_cidades().values()}


def carregar_municipios(uf: str) -> re.Pattern:
    return compilar_municipios(m["municipio-nome"] for m in carregar_cidades().values() if m["UF-sigla"] == uf)


def procurar_estado(texto: str) -> str | None:
    """Pela sigla ou pelo nome. 'São Paulo' é também uma cidade de lá, então não conta."""
    if texto.upper() in UFS.split("|"):
        return texto.upper()
    cidades = carregar_cidades()
    siglas = {normalizar(m["UF-nome"]): m["UF-sigla"] for m in cidades.values()
              if f"{m['UF-nome']} - {m['UF-sigla']}" not in cidades}
    return siglas.get(normalizar(texto))


def procurar_cidade(texto: str) -> tuple[list[str], bool]:
    """As cidades com esse nome, com ou sem a sigla do estado, e se o nome é exato ou só parecido."""
    nomes = defaultdict(list)
    for cidade in carregar_cidades():
        nome = normalizar(cidade)
        nomes[nome].append(cidade)
        nomes[nome[:-3]].append(cidade)
    texto = normalizar(re.sub(r"[/(),]", " ", texto))
    if texto in nomes:
        return nomes[texto], True
    parecidas = [c for nome in get_close_matches(texto, nomes, cutoff=0.75) for c in nomes[nome]]
    return list(dict.fromkeys(parecidas)), False


def alcances(cidade: str) -> dict[str, list[str]]:
    """As opções a partir de uma cidade e o que cada uma inclui. Lista vazia é o estado inteiro."""
    cidades = carregar_cidades()
    nome, uf = cidades[cidade]["municipio-nome"], cidades[cidade]["UF-sigla"]
    vizinhas = [m["municipio-nome"] for m in cidades.values()
                if m["regiao-imediata-id"] == cidades[cidade]["regiao-imediata-id"] and m["municipio-nome"] != nome]
    regiao = {f"{nome} e região ({len(vizinhas) + 1} cidades)": [nome, *vizinhas]} if vizinhas else {}
    return {f"Só {nome}": [nome], **regiao, f"Estado inteiro ({uf})": []}


def compilar_municipios(nomes) -> re.Pattern:
    """Nomes mais longos primeiro, para 'Carmo da Mata' não casar só um pedaço."""
    nomes = "|".join(sorted(map(normalizar, nomes), key=len, reverse=True))
    # "Prefeitura de Florestal" é cidade; "Engenharia Florestal" não.
    nomes = nomes.replace("florestal", "(?<=de )florestal")
    # Carlos Chagas e João Pinheiro são cidades, mas também fundações e ruas.
    return re.compile(rf"(?<!fundacao )(?<!rua )(?<!avenida )\b({nomes})\b", re.IGNORECASE)


def preparar(texto: str) -> str:
    """Sem acento, hífen como espaço, preservando a caixa."""
    letras = unicodedata.normalize("NFD", texto.replace("-", " "))
    return " ".join("".join(c for c in letras if unicodedata.category(c) != "Mn").split())


def normalizar(texto: str) -> str:
    return preparar(texto).lower()


def encontrar(texto: str, municipios: re.Pattern) -> set[str]:
    """Só com maiúscula: 'Datas' é município, 'datas' é palavra de edital."""
    return {m.lower() for m in municipios.findall(preparar(texto)) if not m.islower()}
