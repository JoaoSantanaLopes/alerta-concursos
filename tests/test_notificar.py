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

    def test_agrupa_e_so_devolve_o_que_foi_enviado(self):
        bons, ruim = [concurso(str(n)) for n in range(40)], concurso("x", "Falha" + "x" * 3000)
        mensagens = []

        def telegram(texto, destino):
            mensagens.append((len(texto), destino))
            return "Falha" not in texto

        with patch("notificar._telegram", telegram):
            self.assertEqual(notificar.enviar([], "1", {"canal": "telegram"}), [])
            self.assertEqual(mensagens, [])
            enviados = notificar.enviar([*bons, ruim], "1", {"canal": "telegram"})
        self.assertNotIn(ruim, enviados)
        self.assertGreaterEqual(len(enviados), 30)
        self.assertLess(len(mensagens), 6)
        self.assertTrue(all(tamanho <= 4096 and destino == "1" for tamanho, destino in mensagens))


if __name__ == "__main__":
    unittest.main()
