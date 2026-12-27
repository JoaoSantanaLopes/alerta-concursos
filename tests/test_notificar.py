import unittest
from unittest.mock import patch
import tests  # noqa: F401  (inclui src no caminho)
import notificar


def concurso(link, titulo="Órgão <A>"):
    return {"Concurso": titulo, "Link": link, "UFs": [], "Fonte": "PCI", "Região": "regiao",
            "Inscrição Até": "-", "Cargos Encontrados": "Analista"}


class Mensagem(unittest.TestCase):
    def test_atualizacao_aparece_no_topo(self):
        for link, inicio in {"x-prorroga-inscricoes": "🔄 Inscrições prorrogadas\n📌",
                             "x-retifica-edital": "🔄 Edital retificado\n📌", "x-abre": "📌"}.items():
            with self.subTest(link):
                self.assertTrue(notificar._formatar(concurso(link)).startswith(inicio))
        self.assertIn("Órgão &lt;A&gt;", notificar._formatar(concurso("x")))

    def test_so_devolve_o_que_foi_enviado(self):
        a, b = concurso("a"), concurso("b", "Falha")
        with patch("notificar._telegram", side_effect=lambda texto: "Falha" not in texto):
            self.assertEqual(notificar.enviar([a, b], {"canal": "telegram"}), [a])


if __name__ == "__main__":
    unittest.main()
