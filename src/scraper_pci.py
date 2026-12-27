"""Fonte: PCI Concursos. A listagem traz órgão, prazo e salário; os cargos vêm da notícia."""
import re
import requests
from bs4 import BeautifulSoup
from localidades import UFS, normalizar


NOME = "PCI Concursos"
URL = "https://www.pciconcursos.com.br/concursos/{}/"
REGIOES = ["norte", "nordeste", "centrooeste", "sudeste", "sul"]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
}


def baixar(url: str) -> bytes:
    resposta = requests.get(url, headers=HEADERS, timeout=30)
    resposta.raise_for_status()
    return resposta.content


def listar(estados: list[dict], incluir_nacional: bool) -> list[dict]:
    """O PCI publica uma página por região do país, com uma seção por estado."""
    concursos = []
    for pagina in REGIOES + ["nacional"] * incluir_nacional:
        concursos += ler_listagem(baixar(URL.format(pagina)), estados)
    return concursos


def ler_listagem(html: bytes, estados: list[dict]) -> list[dict]:
    concursos = []
    for item in BeautifulSoup(html, "html.parser").select(".ca"):
        link = item.find("a", href=True)
        secao = item.find_previous(class_="ua")["id"]
        ufs = ufs_do_concurso(secao, link["href"], estados)
        if not ufs and secao != "NACIONAL":
            continue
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


def ufs_do_concurso(secao: str, link: str, estados: list[dict]) -> list[str]:
    """
    Estados pedidos que o concurso atende. A seção é a do estado da sede, mas o link
    lista os demais: '...-distrito-naval-rj-mg-es-abre-...' também vale para MG.
    """
    outros = re.search(rf"-((?:{UFS})(?:(?:-e)?-(?:{UFS}))+)-", link, re.IGNORECASE)
    citadas = {secao, *(outros[1].upper().split("-") if outros else [])}
    return [e["sigla"] for e in estados
            if e["sigla"] in citadas or normalizar(e["regiao"]["nome"]).replace(" ", "").upper() == secao]


def detalhar(concurso: dict) -> dict:
    soup = BeautifulSoup(baixar(concurso["Link"]), "html.parser")
    corpo = soup.select_one("article#noticia [itemprop=articleBody]")
    return {
        **concurso,
        "Cargos": [li.get_text(strip=True) for li in corpo.select("ul li")],
        "Corpo": corpo.get_text(" ", strip=True),
    }
