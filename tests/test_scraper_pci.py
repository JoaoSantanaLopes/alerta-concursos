import unittest
import tests  # noqa: F401  (inclui src no caminho)
from unittest.mock import patch
from scraper_pci import detalhar, ler_listagem

MG = {"sigla": "MG", "regiao": {"nome": "Sudeste"}}


def item(link, detalhes="2 vagas até R$ 5.000,00"):
    return f"""<div class="ca"><a href="{link}">Órgão</a><div class="cd">{detalhes}
    <span>Professor de Ensino Médio Médio / Superior</span></div><div class="ce">28/12/2026 a 27/01/2027</div></div>"""


class Pci(unittest.TestCase):
    def test_listagem(self):
        html = f"""<div class="ca">Anúncio sem link</div><div class="ua" id="RJ"></div>{item("naval-rj-mg-es-abre")}{item("naval-rj-abre")}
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

    def test_formatos_de_vagas_e_salario(self):
        for detalhes, esperado in {
            "1.315 vagas até R$ 13.560,00": ("1.315", "R$ 13.560,00"),
            "2 vagas + CR até R$ 31,67 por hora-aula": ("2", "R$ 31,67 por hora-aula"),
            "Cadastro reserva": ("-", "-"),
        }.items():
            with self.subTest(detalhes):
                [c] = ler_listagem(f'<div class="ua" id="MG"></div>{item("x", detalhes)}'.encode(), [MG])
                self.assertEqual((c["Vagas"], c["Salário Até"]), esperado)

    def test_noticia_sem_lista_de_cargos(self):
        html = """<article id="noticia"><div itemprop="articleBody"><p>O edital é para Técnico em
        Informática. A prova terá questões de informática.</p>{}</div></article>"""
        tabela = "<table><tr><td>Médico</td><td>Superior</td></tr></table>"
        for lista, esperado in {"": 1, "<ul><li>Médico</li></ul>": 1, "<ol><li>Médico</li></ol>": 1, tabela: 1}.items():
            with patch("scraper_pci.baixar", return_value=html.format(lista).encode()):
                cargos = detalhar({"Link": "x"})["Cargos"]
            self.assertEqual(len(cargos), esperado)
            self.assertIn("Médico" if lista else "Técnico em", cargos[0])


if __name__ == "__main__":
    unittest.main()
