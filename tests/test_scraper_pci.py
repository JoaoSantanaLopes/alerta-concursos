import unittest
import tests  # noqa: F401  (inclui src no caminho)
from scraper_pci import ler_listagem

MG = {"sigla": "MG", "regiao": {"nome": "Sudeste"}}


def item(link):
    return f"""<div class="ca"><a href="{link}">Órgão</a><div class="cd">2 vagas até R$ 5.000,00
    <span>Médio / Superior</span></div><div class="ce">28/12/2026 a 27/01/2027</div></div>"""


class Pci(unittest.TestCase):
    def test_listagem(self):
        html = f"""<div class="ua" id="RJ"></div>{item("naval-rj-mg-es-abre")}{item("naval-rj-abre")}
        <div class="ua" id="MG"></div>{item("betim-mg-abre")}
        <div class="ua" id="SUDESTE"></div>{item("orgao-regional")}
        <div class="ua" id="NACIONAL"></div>{item("uniao-abre")}"""
        concursos = ler_listagem(html.encode(), [MG])
        self.assertEqual([(c["Link"], c["UFs"]) for c in concursos], [
            ("naval-rj-mg-es-abre", ["MG"]), ("betim-mg-abre", ["MG"]),
            ("orgao-regional", ["MG"]), ("uniao-abre", []),
        ])
        self.assertEqual(
            {campo: concursos[0][campo] for campo in ("Vagas", "Nível", "Salário Até", "Inscrição Até")},
            {"Vagas": "2", "Nível": "Médio/Superior", "Salário Até": "R$ 5.000,00", "Inscrição Até": "27/01/2027"},
        )


if __name__ == "__main__":
    unittest.main()
