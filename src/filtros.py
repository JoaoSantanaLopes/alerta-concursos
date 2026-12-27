"""Regras que decidem se um concurso interessa a alguém."""
import re
from datetime import date, datetime
from localidades import UFS, encontrar, normalizar, preparar


NA_REGIAO = "regiao"
FORA = "fora"
INDETERMINADO = "indeterminado"

# A partir de mil reais, para não confundir taxa de inscrição com salário.
VALOR = r"R\$ ?\d{1,3}(?:\.\d{3})+,\d\d"


def ainda_aberto(concurso: dict) -> bool:
    """Sem data, considera aberto."""
    if re.search("cancelado|suspenso", concurso["Situação"].lower()):
        return False
    try:
        return datetime.strptime(concurso["Inscrição Até"], "%d/%m/%Y").date() >= date.today()
    except ValueError:
        return True


def resolver_regiao(concurso: dict, texto: str, pessoa: dict, municipios: dict) -> str:
    """Compara as cidades citadas no texto com as da pessoa. Sem 'UFs', o concurso é nacional."""
    if concurso["UFs"]:
        ufs = set(concurso["UFs"]) & set(pessoa["ufs"])
    else:
        ufs = pessoa["ufs"] if pessoa["incluir_nacional"] else []
    if not ufs:
        return FORA

    pedidas = ", ".join(f"de {c.title()}" for c in pessoa["cidades"])
    resultado = INDETERMINADO
    for uf in ufs:
        citadas = encontrar(texto, municipios[uf])
        # Estado em que a pessoa não listou nenhuma cidade vale inteiro.
        if citadas & (encontrar(pedidas, municipios[uf]) or citadas):
            return NA_REGIAO
        if citadas:
            resultado = FORA
    return resultado


def cargos_da_area(cargos: list[str], area: dict) -> list[str]:
    """
    Radicais casam início de palavra; siglas, a palavra inteira. A exclusão apaga
    só o trecho conhecido: o que sobra do cargo ainda pode casar.
    """
    padrao = "|".join([rf"\b{normalizar(r)}" for r in area["radicais"]]
                      + [rf"\b{normalizar(s)}\b" for s in area["siglas"]])
    exclusoes = "|".join(map(normalizar, area["exclusoes"])) or "$^"
    return [c for c in dict.fromkeys(cargos)
            if re.search(padrao, re.sub(exclusoes, " ", normalizar(c)))]


def aceita_local(cargo: str, ufs: list[str]) -> bool:
    """
    'Informática (Manaus-AM)' só serve para quem pediu o AM. A sigla só conta colada a um
    nome: em 'Sistemas de Computação (SC)' ou '15 AC' ela não é estado. Na dúvida, aceita.
    """
    citadas = re.findall(rf"\b[A-ZÀ-Ú][a-zà-ú]+[-/]({UFS})\b", cargo)
    return not citadas or bool(set(citadas) & set(ufs))


def descrever_salario(concurso: dict, cargos: list[str]) -> str:
    """O salário dos cargos encontrados ou, se a notícia não disser, a faixa do edital."""
    valores = list(dict.fromkeys(v for c in cargos for v in re.findall(VALOR, c)))
    if valores:
        parcial = any(not re.search(VALOR, c) for c in cargos)
        return " / ".join(valores) + (" (de parte dos cargos)" if parcial else "")
    maximo = concurso.get("Salário Até", "-")
    if maximo == "-":
        return "-"
    faixa = re.search(rf"({VALOR})[^R$]{{1,25}}{re.escape(maximo)}", concurso["Corpo"])
    return f"{faixa[1]} a {maximo} (faixa do edital)" if faixa else f"até {maximo} (maior do edital)"


def avaliar(concurso: dict, pessoas: list[dict], municipios: dict) -> dict | None:
    """O concurso com 'Cargos Encontrados' e 'Região', ou None se não interessa a ninguém."""
    texto = " | ".join([concurso["Concurso"], concurso["Corpo"], *concurso["Cargos"]])
    for pessoa in pessoas:
        cargos = [c for c in cargos_da_area(concurso["Cargos"], pessoa["area"])
                  if aceita_local(c, pessoa["ufs"])]
        regiao = resolver_regiao(concurso, texto, pessoa, municipios)
        if cargos and regiao != FORA:
            return {**concurso, "Cargos Encontrados": " | ".join(cargos), "Região": regiao,
                    "Salário": descrever_salario(concurso, cargos)}
    return None


def chave(concurso: dict, municipios: dict) -> str | None:
    """Órgão e prazo, iguais no PCI e no Ache. None se não der para identificar o órgão."""
    titulo = preparar(concurso["Concurso"])
    municipal = re.search(r"prefeitura|camara", titulo.lower())
    if municipal:
        nomes = [c for uf in concurso["UFs"] for c in encontrar(titulo, municipios[uf])]
    else:
        nomes = [s for s in re.findall(r"\b[A-Z]{2,}\b", titulo) if s not in concurso["UFs"]]
    if not nomes or concurso["Inscrição Até"] == "-":
        return None
    orgao = f"{municipal[0]} {nomes[0]}" if municipal else nomes[0]
    return f"chave:{concurso['UFs']}|{orgao}|{concurso['Inscrição Até']}"
