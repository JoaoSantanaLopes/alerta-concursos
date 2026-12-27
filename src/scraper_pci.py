"""Fonte: PCI Concursos. A listagem traz órgão, prazo e salário; os cargos vêm da notícia."""
import re
import requests
from bs4 import BeautifulSoup
from localidades import normalizar


NOME = "PCI Concursos"
URL = "https://www.pciconcursos.com.br/concursos/{}/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
}


def baixar(url: str) -> bytes:
    resposta = requests.get(url, headers=HEADERS, timeout=30)
    resposta.raise_for_status()
    return resposta.content


def listar(estados: list[dict], incluir_nacional: bool) -> list[dict]:
    """O PCI publica uma página por região do país, com uma seção por estado."""
    regioes = {}
    for estado in estados:
        regiao = normalizar(estado["regiao"]["nome"]).replace(" ", "")
        regioes.setdefault(regiao, []).append(estado["sigla"])

    concursos = []
    for regiao, ufs in regioes.items():
        soup = BeautifulSoup(baixar(URL.format(regiao)), "html.parser")
        for uf in ufs:
            concursos += extrair_secao(soup, uf, [uf])
        concursos += extrair_secao(soup, regiao.upper(), ufs)
    if incluir_nacional:
        soup = BeautifulSoup(baixar(URL.format("nacional")), "html.parser")
        concursos += extrair_secao(soup, "NACIONAL", [])
    return concursos


def extrair_secao(soup: BeautifulSoup, secao: str, ufs: list[str]) -> list[dict]:
    """A seção é ancorada pelo id do cabeçalho ('MG', 'NACIONAL'), não pelo texto."""
    cabecalho = soup.find(id=secao)
    concursos = []
    for item in cabecalho.find_all_next(class_="ca") if cabecalho else []:
        if item.find_previous(class_="ua") is not cabecalho:
            break
        link = item.find("a", href=True)
        detalhes = " ".join(t.get_text() for t in item.select(".cd"))
        situacao = " ".join(t.get_text(" ", strip=True) for t in item.select(".ce"))
        concursos.append({
            "Fonte": NOME,
            "Concurso": link.get_text(strip=True),
            "Vagas": "".join(re.findall(r"(\d+) vaga", detalhes)) or "-",
            "Nível": "/".join(re.findall(r"Superior|Médio", detalhes)) or "-",
            "Salário Até": "".join(re.findall(r"R\$ *[\d.,]+", detalhes)) or "-",
            "Inscrição Até": (["-"] + re.findall(r"\d+/\d+/\d+", situacao))[-1],
            "Situação": situacao,
            "Link": link["href"],
            "UFs": ufs,
        })
    return concursos


def detalhar(concurso: dict) -> dict:
    soup = BeautifulSoup(baixar(concurso["Link"]), "html.parser")
    corpo = soup.select_one("article#noticia [itemprop=articleBody]")
    return {
        **concurso,
        "Cargos": [li.get_text(strip=True) for li in corpo.select("ul li")],
        "Corpo": corpo.get_text(" ", strip=True),
    }
