"""Estados e municípios do IBGE, usados para identificar a região de um concurso."""
import re
import unicodedata
import requests


URL_ESTADOS = "https://servicodados.ibge.gov.br/api/v1/localidades/estados"
UFS = "AC|AL|AM|AP|BA|CE|DF|ES|GO|MA|MG|MS|MT|PA|PB|PE|PI|PR|RJ|RN|RO|RR|RS|SC|SE|SP|TO"


def carregar_estados() -> dict[str, dict]:
    return {e["sigla"]: e for e in requests.get(URL_ESTADOS, timeout=30).json()}


def carregar_municipios(uf: str) -> re.Pattern:
    resposta = requests.get(f"{URL_ESTADOS}/{uf}/municipios", timeout=30)
    return compilar_municipios(m["nome"] for m in resposta.json())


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
