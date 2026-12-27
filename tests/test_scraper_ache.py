import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import patch
import tests  # noqa: F401  (inclui src no caminho)
import scraper_ache

NOTICIA = """<article><h1>Concurso Betim-MG</h1>
<table><tr><td>Encerra inscrições</td><td>27/01/2027</td></tr>
<tr><td>Salários até</td><td>R$ 5.010,16</td></tr></table>
<h2>Cargos, vagas e salários</h2>
<table><tr><th>Função</th><th>Requisitos</th><th>Taxa</th><th>Salário</th></tr>
<tr><td>Analista de Sistemas</td><td>Superior em Informática</td><td>R$ 90,00</td><td>R$ 4.100,50</td></tr></table>
<ul><li>Médico (2)</li><li>Assistente (1) - Exige curso de Informática</li></ul>
<p>Níveis médio e superior.</p><h2>Provas</h2><ul><li>Noções de Informática: 10 questões</li></ul>
<h2>Sobre o autor</h2><p>Fulano de Uberaba</p></article>""".encode()


def detalhar(html):
    with patch("scraper_ache.baixar", return_value=html):
        return scraper_ache.detalhar({"Link": "", "Concurso": "Concurso Betim-MG", "Resumo": "Resumo"})


class Ache(unittest.TestCase):
    def test_rss_so_com_noticias_recentes(self):
        hoje = datetime.now(timezone.utc)
        itens = "".join(
            f"<item><title>{t}</title><link>l</link><pubDate>{format_datetime(d)}</pubDate></item>"
            for t, d in [("novo", hoje), ("velho", hoje - timedelta(days=90))]
        )
        [item] = scraper_ache.ler_rss(f"<rss>{itens}</rss>".encode(), ["MG"])
        self.assertEqual((item["Concurso"], item["UFs"]), ("novo", ["MG"]))

    def test_noticia(self):
        noticia = detalhar(NOTICIA)
        self.assertEqual(noticia["Inscrição Até"], "27/01/2027")
        self.assertEqual(noticia["Salário Até"], "R$ 5.010,16")
        self.assertEqual(noticia["Nível"], "Médio/Superior")
        self.assertNotIn("Uberaba", noticia["Corpo"])
        self.assertLessEqual({"Analista de Sistemas - R$ 4.100,50", "Médico (2)", "Assistente (1)"}, set(noticia["Cargos"]))
        self.assertFalse([c for c in noticia["Cargos"] if "Informática" in c])

    def test_sem_lista_usa_as_frases(self):
        html = "<article><p>Vaga para Analista de Sistemas. A taxa é paga no sistema.</p></article>".encode()
        self.assertEqual(detalhar(html)["Nível"], "-")
        self.assertEqual(detalhar(html)["Cargos"][0], "Vaga para Analista de Sistemas.")
        self.assertEqual(len(detalhar(html)["Cargos"]), 3)


if __name__ == "__main__":
    unittest.main()
