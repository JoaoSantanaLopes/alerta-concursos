"""
Scraper PCI Concursos.
Busca concursos por seção, resolve a região pelos municípios citados e
identifica vagas da área de interesse. Os filtros são passados pelo chamador.
"""
import re
import time
import requests
import pandas as pd
from bs4 import BeautifulSoup
from localidades import normalizar, encontrar


URL = "https://www.pciconcursos.com.br/concursos/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
}

NA_REGIAO = "regiao"
FORA = "fora"
INDETERMINADO = "indeterminado"


def buscar_concursos(secao: str) -> pd.DataFrame:
    html = requests.get(URL, headers=HEADERS, timeout=30).text
    soup = BeautifulSoup(html, "html.parser")

    uf_div = soup.find("div", class_="uf", string=secao)
    if not uf_div:
        return pd.DataFrame()

    concursos = []
    for item in uf_div.find_all_next(class_="ca"):
        uf_anterior = item.find_previous("div", class_="uf")
        if uf_anterior and uf_anterior.get_text(strip=True) != secao:
            break

        link_tag = item.find("a", href=True)
        cd_tag = item.find(class_="cd")
        ce_tag = item.find(class_="ce")

        cargo = ""
        if cd_tag:
            span = cd_tag.find("span")
            if span:
                texto = span.find(string=True, recursive=False)
                cargo = texto.strip() if texto else ""

        concursos.append({
            "Concurso": link_tag.get_text(strip=True) if link_tag else "",
            "Cargo": cargo,
            "Vagas": "".join(re.findall(r"(\d+) vaga", cd_tag.get_text() if cd_tag else "")) or "-",
            "Nível": "/".join(re.findall(r"Superior|Médio", cd_tag.get_text() if cd_tag else "")) or "-",
            "Salário Até": "".join(re.findall(r"R\$ *[\d.,]+", cd_tag.get_text() if cd_tag else "")) or "-",
            "Inscrição Até": "".join(re.findall(r"\d+/\d+/\d+", ce_tag.get_text() if ce_tag else "")) or "-",
            "Link": link_tag["href"] if link_tag else "",
            "Origem": secao,
        })

    return pd.DataFrame(concursos)


def filtrar_por_data(df: pd.DataFrame) -> pd.DataFrame:
    """Remove concursos cuja inscrição já encerrou."""
    from datetime import date

    if df.empty:
        return df

    def ainda_aberto(data_str):
        if not data_str or data_str == "-":
            return True
        try:
            dia, mes, ano = (int(p) for p in data_str.split("/"))
            if ano < 100:
                ano += 2000
            return date(ano, mes, dia) >= date.today()
        except (ValueError, IndexError):
            return True

    return df[df["Inscrição Até"].apply(ainda_aberto)].reset_index(drop=True)


def pre_filtrar_regiao(df: pd.DataFrame, municipios: re.Pattern,
                       cidades_regiao: set[str]) -> pd.DataFrame:
    """
    Descarta pelo título apenas quem cita município fora da região.
    Quem não cita cidade nenhuma segue adiante para ser resolvido pela página.
    """
    if df.empty:
        return df

    def manter(titulo):
        citadas = encontrar(titulo, municipios)
        return not citadas or bool(citadas & cidades_regiao)

    return df[df["Concurso"].apply(manter)].reset_index(drop=True)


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
        ul = body.find("ul")
        cargos = [li.get_text(strip=True) for li in ul.find_all("li")] if ul else []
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
    exclusoes = [normalizar(e) for e in exclusoes]
    encontrados = []
    for cargo in cargos:
        alvo = normalizar(cargo)
        if area.search(alvo) and not any(e in alvo for e in exclusoes):
            encontrados.append(cargo)
    return encontrados


def filtrar_relevantes(df: pd.DataFrame, municipios: re.Pattern, cidades_regiao: set[str],
                       area: re.Pattern, exclusoes: list[str]) -> pd.DataFrame:
    """
    Visita cada concurso e mantém os que têm vaga na área e não estão fora da região.
    Anexa as colunas 'Cargos Encontrados', 'Região' e 'Corpo'.
    """
    if df.empty:
        return df

    resultados = []
    for _, row in df.iterrows():
        detalhes = buscar_detalhes(row["Link"])
        cargos = detalhes["cargos"]

        encontrados = detectar_ti(cargos, area, exclusoes)
        if encontrados:
            regiao = resolver_regiao(
                [row["Concurso"], detalhes["corpo"], " ".join(cargos)],
                municipios,
                cidades_regiao,
            )
            if regiao != FORA:
                linha = row.to_dict()
                linha["Cargos Encontrados"] = " | ".join(encontrados)
                linha["Região"] = regiao
                linha["Corpo"] = detalhes["corpo"]
                resultados.append(linha)
                print(f"  ✅ {row['Concurso']} [{regiao}]")

        time.sleep(0.3)

    return pd.DataFrame(resultados) if resultados else pd.DataFrame()
