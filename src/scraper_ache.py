"""Fonte: Ache Concursos. O RSS de cada estado traz as novidades; o resto vem da notícia."""
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from bs4 import BeautifulSoup
from filtros import VALOR
from localidades import normalizar
from scraper_pci import baixar


NOME = "Ache Concursos"
URL_RSS = "https://www.acheconcursos.com.br/rss/concursos-{}"

CAMPOS = {
    "Inscrição Até": r"Encerra inscrições\s+(\d\d/\d\d/\d{4})",
    "Salário Até": r"Salários até\s+(R\$ *[\d.,]+)",
    "Vagas": r"Total de vagas\s+([\d.]+)",
}

# Seções e frases que citam matérias, taxas e requisitos, e não cargos.
NAO_E_CARGO = re.compile(
    r"\b(prova|etapa|fase|inscri|taxa|isenc|document|autor|conteudo|disciplina|"
    r"cronograma|datas|titulos|como |exige|devem ter)"
)


def listar(estados: list[dict], incluir_nacional: bool) -> list[dict]:
    secoes = [(normalizar(e["nome"]).replace(" ", "-"), [e["sigla"]]) for e in estados]
    if incluir_nacional:
        secoes.append(("brasil", []))
    return [c for secao, ufs in secoes for c in ler_rss(baixar(URL_RSS.format(secao)), ufs)]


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


def extrair_cargos(artigo) -> list[str]:
    """Itens de lista e primeira coluna das tabelas. Sem nenhum dos dois, as frases do texto."""
    def tags(seletor):
        for tag in artigo.select(seletor):
            secao = tag.find_previous(["h2", "h3"])
            if not secao or not NAO_E_CARGO.search(normalizar(secao.get_text())):
                yield tag

    def cargo(tag):
        # "Assistente (1) - Exige curso de informática": o requisito não é o cargo.
        nome = re.split(r" [-–] (?:Exige|Pede)", tag.get_text(" ", strip=True))[0]
        salario = tag.name == "td" and re.search(VALOR, tag.parent.get_text(" "))
        return f"{nome} - {salario[0]}" if salario else nome

    cargos = [cargo(tag) for tag in tags("li, td:first-child")]
    frases = (f for p in tags("p") for f in re.split(r"(?<=[.;]) ", p.get_text(" ", strip=True)))
    return cargos or [f for f in frases if not NAO_E_CARGO.search(normalizar(f))]
