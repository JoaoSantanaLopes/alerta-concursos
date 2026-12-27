"""Acha os cargos em uma notícia, em qualquer das fontes."""
import re
from filtros import VALOR
from localidades import normalizar


# Seções e frases que citam matérias, taxas e requisitos, e não cargos.
NAO_E_CARGO = re.compile(
    r"\b(prova|etapa|fase|inscri|taxa|isenc|document|autor|conteudo|disciplina|"
    r"cronograma|datas|titulos|como |exige|devem ter)"
)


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
