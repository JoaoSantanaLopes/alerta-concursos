"""Fonte: Ache Concursos. O RSS de cada estado traz as novidades; o resto vem da notícia."""
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from bs4 import BeautifulSoup
from localidades import normalizar
from pagina import extrair_cargos
from rede import baixar


NOME = "Ache Concursos"
URL_RSS = "https://www.acheconcursos.com.br/rss/concursos-{}"

CAMPOS = {
    "Inscrição Até": r"Encerra inscrições\s+(\d\d/\d\d/\d{4})",
    "Salário Até": r"Salários até\s+(R\$ *[\d.,]+)",
    "Vagas": r"Total de vagas\s+([\d.]+)",
}


def secoes(estados: list[dict], incluir_nacional: bool) -> list[tuple]:
    feeds = [(normalizar(e["nome"]).replace(" ", "-"), [e["sigla"]]) for e in estados]
    if incluir_nacional:
        feeds.append(("brasil", []))
    return feeds


def listar(secao: str, ufs: list[str]) -> list[dict]:
    return ler_rss(baixar(URL_RSS.format(secao)), ufs)


def ler_rss(xml: bytes, ufs: list[str]) -> list[dict]:
    """O feed nacional guarda um ano de notícias; o que passa de 60 dias já encerrou."""
    limite = datetime.now(timezone.utc) - timedelta(days=60)
    return [
        {
            "Fonte": NOME,
            "Concurso": item.findtext("title"),
            "Resumo": item.findtext("description"),
            "Situação": item.findtext("title"),
            "Inscrição Até": "-",
            "Link": item.findtext("link"),
            "UFs": ufs,
        }
        for item in ET.fromstring(xml).iter("item")
        if parsedate_to_datetime(item.findtext("pubDate")) >= limite
    ]


def detalhar(concurso: dict) -> dict:
    artigo = BeautifulSoup(baixar(concurso["Link"]), "html.parser").article
    corpo = artigo.get_text(" ", strip=True).split("Sobre o autor")[0]
    campos = {nome: achado[1] for nome, padrao in CAMPOS.items() if (achado := re.search(padrao, corpo))}
    # "Superior a" é comparação de valor, não escolaridade.
    niveis = set(re.findall(r"\b(médio|superior)\b(?! a\b)", corpo.lower()))
    campos["Nível"] = "/".join(sorted(n.capitalize() for n in niveis)) or "-"
    cargos = extrair_cargos(artigo) + [concurso["Concurso"], concurso["Resumo"]]
    return {**concurso, **campos, "Corpo": corpo, "Cargos": cargos}
