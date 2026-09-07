"""
Scraper PCI Concursos.
Busca concursos por seção, resolve a região pelos municípios citados e
identifica vagas da área de interesse. Os filtros são passados pelo chamador.
"""
import re
import time
from datetime import date
import requests
from bs4 import BeautifulSoup
from localidades import normalizar, encontrar


URL_REGIAO = "https://www.pciconcursos.com.br/concursos/{regiao}/"
URL_NACIONAL = "https://www.pciconcursos.com.br/concursos/nacional/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
}

NA_REGIAO = "regiao"
FORA = "fora"
INDETERMINADO = "indeterminado"

ENCERRADOS = ("cancelado", "suspenso")

# Abaixo disso não dá para distinguir semana fraca de scraper cego.
MINIMO_PARA_SUSPEITAR = 5


def _extrair_secao(soup: BeautifulSoup, secao: str) -> list[dict]:
    """A seção é ancorada pelo id do cabeçalho ('MG', 'NACIONAL'), não pelo texto."""
    cabecalho = soup.find(id=secao)
    if not cabecalho:
        return []

    concursos = []
    for item in cabecalho.find_all_next(class_="ca"):
        if item.find_previous(class_="ua") is not cabecalho:
            break

        link_tag = item.find("a", href=True)
        cd_tag = item.find(class_="cd")
        ce_tag = item.find(class_="ce")
        cd_texto = cd_tag.get_text() if cd_tag else ""
        ce_texto = ce_tag.get_text(" ", strip=True) if ce_tag else ""
        datas = re.findall(r"\d+/\d+/\d+", ce_texto)

        cargo = ""
        if cd_tag:
            span = cd_tag.find("span")
            if span:
                texto = span.find(string=True, recursive=False)
                cargo = texto.strip() if texto else ""

        concursos.append({
            "Concurso": link_tag.get_text(strip=True) if link_tag else "",
            "Cargo": cargo,
            "Vagas": "".join(re.findall(r"(\d+) vaga", cd_texto)) or "-",
            "Nível": "/".join(re.findall(r"Superior|Médio", cd_texto)) or "-",
            "Salário Até": "".join(re.findall(r"R\$ *[\d.,]+", cd_texto)) or "-",
            "Inscrição Até": datas[-1] if datas else "-",
            "Situação": ce_texto,
            "Link": link_tag["href"] if link_tag else "",
            "Origem": secao,
        })

    return concursos


def buscar_concursos(url: str, secoes: list[str]) -> list[dict]:
    """Baixa a página uma vez e extrai todas as seções pedidas dela."""
    html = requests.get(url, headers=HEADERS, timeout=30).text
    soup = BeautifulSoup(html, "html.parser")
    return [linha for secao in secoes for linha in _extrair_secao(soup, secao)]


def verificar_coleta(concursos: list[dict], fontes: list[tuple[str, list[str]]]) -> None:
    """
    Listagem vazia não é dia parado: o PCI sempre tem centenas de concursos abertos.
    Falhar alto aqui é o que evita meses de silêncio depois de uma mudança no site.
    """
    if not concursos:
        raise RuntimeError(
            "Nenhum concurso encontrado em nenhuma fonte. O PCI provavelmente mudou a "
            f"estrutura da listagem. Fontes consultadas: {[url for url, _ in fontes]}"
        )


def _ainda_aberto(concurso: dict) -> bool:
    if any(e in normalizar(concurso.get("Situação", "")) for e in ENCERRADOS):
        return False

    data_str = concurso["Inscrição Até"]
    if not data_str or data_str == "-":
        return True
    try:
        dia, mes, ano = (int(p) for p in data_str.split("/"))
        if ano < 100:
            ano += 2000
        return date(ano, mes, dia) >= date.today()
    except (ValueError, IndexError):
        return True


def filtrar_por_data(concursos: list[dict]) -> list[dict]:
    """Remove concursos com inscrição encerrada, cancelada ou suspensa."""
    return [c for c in concursos if _ainda_aberto(c)]


def pre_filtrar_regiao(concursos: list[dict], municipios: re.Pattern,
                       cidades_regiao: set[str]) -> list[dict]:
    """
    Descarta pelo título apenas quem cita município fora da região.
    Quem não cita cidade nenhuma segue adiante para ser resolvido pela página.
    """
    def manter(concurso):
        citadas = encontrar(concurso["Concurso"], municipios)
        return not citadas or bool(citadas & cidades_regiao)

    return [c for c in concursos if manter(c)]


def buscar_detalhes(url: str) -> dict:
    """Cargos listados e texto da notícia, em uma única requisição."""
    try:
        html = requests.get(url, headers=HEADERS, timeout=30).text
        soup = BeautifulSoup(html, "html.parser")
        article = soup.find("article", id="noticia")
        if not article:
            return {"cargos": [], "corpo": ""}
        body = article.find(attrs={"itemprop": "articleBody"})
        if not body:
            return {"cargos": [], "corpo": ""}
        cargos = [
            li.get_text(strip=True)
            for ul in body.find_all("ul")
            for li in ul.find_all("li")
        ]
        return {"cargos": cargos, "corpo": body.get_text(" ", strip=True)}
    except Exception as e:
        print(f"  ⚠️ Erro ao buscar detalhes de {url}: {e}")
        return {"cargos": [], "corpo": ""}


def resolver_regiao(textos: list[str], municipios: re.Pattern,
                    cidades_regiao: set[str]) -> str:
    """Classifica o concurso pelos municípios citados em título, corpo e cargos."""
    citadas = set()
    for texto in textos:
        citadas |= encontrar(texto, municipios)

    if citadas & cidades_regiao:
        return NA_REGIAO
    if citadas:
        return FORA
    return INDETERMINADO


def compilar_area(radicais: list[str], siglas: list[str]) -> re.Pattern:
    """Radicais casam início de palavra; siglas casam a palavra inteira."""
    partes = [rf"\b{re.escape(normalizar(r))}" for r in radicais]
    partes += [rf"\b{re.escape(normalizar(s))}\b" for s in siglas]
    return re.compile("|".join(partes))


def detectar_ti(cargos: list[str], area: re.Pattern, exclusoes: list[str]) -> list[str]:
    """A exclusão apaga o trecho conhecido; o que sobra ainda pode casar com a área."""
    exclusoes = [normalizar(e) for e in exclusoes]
    encontrados = []
    for cargo in cargos:
        alvo = normalizar(cargo)
        for exclusao in exclusoes:
            alvo = alvo.replace(exclusao, " ")
        if area.search(alvo):
            encontrados.append(cargo)
    return encontrados


def filtrar_relevantes(concursos: list[dict], municipios: re.Pattern, cidades_regiao: set[str],
                       area: re.Pattern, exclusoes: list[str]) -> list[dict]:
    """
    Visita cada concurso e mantém os que têm vaga na área e não estão fora da região.
    Acrescenta as chaves 'Cargos Encontrados', 'Região' e 'Corpo'.
    """
    relevantes = []
    sem_cargos = 0
    for concurso in concursos:
        detalhes = buscar_detalhes(concurso["Link"])
        cargos = detalhes["cargos"]
        sem_cargos += not cargos

        encontrados = detectar_ti(cargos, area, exclusoes)
        if encontrados:
            regiao = resolver_regiao(
                [concurso["Concurso"], detalhes["corpo"], " ".join(cargos)],
                municipios,
                cidades_regiao,
            )
            if regiao != FORA:
                relevantes.append({
                    **concurso,
                    "Cargos Encontrados": " | ".join(encontrados),
                    "Região": regiao,
                    "Corpo": detalhes["corpo"],
                })
                print(f"  ✅ {concurso['Concurso']} [{regiao}]")

        time.sleep(0.3)

    if sem_cargos == len(concursos) >= MINIMO_PARA_SUSPEITAR:
        raise RuntimeError(
            f"Nenhuma das {len(concursos)} notícias trouxe lista de cargos. O PCI "
            "provavelmente mudou a estrutura da página de notícia."
        )

    return relevantes
