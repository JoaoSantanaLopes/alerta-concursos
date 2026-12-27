"""Fonte: PCI Concursos. A listagem traz órgão, prazo e salário; os cargos vêm da notícia."""
import re
from bs4 import BeautifulSoup
from localidades import UFS, normalizar
from pagina import extrair_cargos
from rede import baixar


NOME = "PCI Concursos"
URL = "https://www.pciconcursos.com.br/concursos/{}/"
REGIOES = ["norte", "nordeste", "centrooeste", "sudeste", "sul"]


def secoes(estados: list[dict], incluir_nacional: bool) -> list[tuple]:
    """O PCI publica uma página por região do país, com uma seção por estado."""
    return [(pagina, estados) for pagina in REGIOES + ["nacional"] * incluir_nacional]


def listar(pagina: str, estados: list[dict]) -> list[dict]:
    return ler_listagem(baixar(URL.format(pagina)), estados)


def ler_listagem(html: bytes, estados: list[dict]) -> list[dict]:
    concursos = []
    for item in BeautifulSoup(html, "html.parser").select(".ca:has(a[href])"):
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
            "Vagas": "".join(re.findall(r"([\d.]+) vaga", detalhes)) or "-",
            "Nível": "/".join(dict.fromkeys(re.findall(r"Superior|Médio", detalhes))) or "-",
            "Salário Até": "".join(re.findall(r"R\$ *[\d.,]+(?: por hora(?:[-/ ]aula)?)?", detalhes)) or "-",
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
    corpo = soup.select_one("article [itemprop=articleBody]") or soup.article
    return {
        **concurso,
        "Cargos": extrair_cargos(corpo),
        "Corpo": corpo.get_text(" ", strip=True),
    }
