import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import tests  # noqa: F401  (inclui src no caminho)
import main
from localidades import compilar_municipios
from repository import SQLite

MUNICIPIOS = {"MG": compilar_municipios(["Betim"])}


def pessoa(radical):
    return {"ufs": ["MG"], "cidades": [], "incluir_nacional": True,
            "area": {"radicais": [radical], "siglas": [], "exclusoes": []}}


def fonte(nome, *itens):
    """Fonte falsa que anota as páginas abertas."""
    def detalhar(c):
        abertas.append(c["Link"])
        if c.get("falha"):
            raise OSError("fora do ar")
        return {**c, "Corpo": "texto"}

    abertas = []
    lista = [{"Fonte": nome, "Concurso": "Prefeitura de Betim", "UFs": ["MG"], "Situação": "",
              "Inscrição Até": "04/02/2099", "Cargos": ["Analista de Sistemas"], **i} for i in itens]
    def listar(secao):
        if secao == "fora":
            raise OSError("página fora do ar")
        return lista

    return SimpleNamespace(NOME=nome, secoes=lambda *_: [("única",)], listar=listar, detalhar=detalhar, abertas=abertas)


@patch("main.time.sleep", lambda _: None)
class Busca(unittest.TestCase):
    def setUp(self):
        self.repo = SQLite(":memory:")
        self.addCleanup(self.repo.conn.close)

    def buscar(self, f, radical="sistema", tempo=60):
        self.erros = []
        fim = time.monotonic() + tempo
        return main.buscar_novos(f, [], [pessoa(radical)], MUNICIPIOS, self.repo, fim, self.erros)

    def test_descartado_so_reabre_se_a_preferencia_mudar(self):
        f = fonte("A", {"Link": "1", "Cargos": ["Médico"]})
        self.assertEqual(self.buscar(f), [])
        self.buscar(f)
        self.assertEqual(f.abertas, ["1"])
        self.assertEqual(len(self.buscar(f, "medic")), 1)

    def test_nao_abre_estado_que_ninguem_pediu_nem_enviado(self):
        self.repo.gravar("2", concurso="já enviado")
        f = fonte("A", {"Link": "1", "UFs": ["RJ"]}, {"Link": "2"})
        self.assertEqual(self.buscar(f), [])
        self.assertEqual(f.abertas, [])

    def test_pagina_com_erro_e_tentada_de_novo(self):
        f = fonte("A", {"Link": "1", "falha": True})
        self.buscar(f)
        self.buscar(f)
        self.assertEqual(f.abertas, ["1", "1"])

    def test_site_ilegivel_e_erro(self):
        ruins = {
            "listagem vazia": [],
            "só 0 de 5": [{"Link": str(n), "falha": True} for n in range(5)],
            "só 2 de 6": [{"Link": str(n), "Inscrição Até": "-" if n > 1 else "04/02/2099"} for n in range(6)],
        }
        for erro, itens in ruins.items():
            with self.subTest(erro):
                novos = self.buscar(fonte("A", *itens))
                self.assertIn(erro, self.erros[0])
                self.assertEqual(len(novos), 6 if "6" in erro else 0)

    def test_pagina_fora_do_ar_nao_perde_as_outras(self):
        f = fonte("A", {"Link": "1"})
        f.secoes = lambda *_: [("fora",), ("única",)]
        self.assertEqual(len(self.buscar(f)), 1)
        self.assertEqual(self.erros, ["A, página fora: página fora do ar"])

    def test_sem_tempo_envia_o_que_ja_achou(self):
        f = fonte("A", {"Link": "1"}, {"Link": "2"})
        self.assertEqual(self.buscar(f, tempo=-1), [])
        self.assertIn("2 notícia(s) ficaram", self.erros[0])

    def test_falha_vira_aviso(self):
        cfg = {"notificacao": {"canal": "telegram"}}
        with patch("main.carregar_config", return_value=cfg), patch("notificar._telegram") as telegram, \
                patch("main.executar", side_effect=OSError("<IBGE>")), self.assertRaises(OSError):
            main.main()
        self.assertIn("&lt;IBGE&gt;", telegram.call_args[0][0])

    def test_repetido_sai_uma_vez_entre_fontes(self):
        pci = self.buscar(fonte("PCI", {"Link": "1"}, {"Link": "2"}))
        ache = self.buscar(fonte("Ache", {"Link": "3"}))
        unicos = main.tirar_repetidos(pci + ache, MUNICIPIOS, self.repo)
        self.assertEqual([c["Link"] for c in unicos], ["1", "2"])
        self.assertTrue(self.repo.ler("3"))

    def test_repetido_de_execucao_anterior(self):
        [ache] = main.tirar_repetidos(self.buscar(fonte("Ache", {"Link": "3"})), MUNICIPIOS, self.repo)
        self.repo.gravar(ache["Chave"], concurso="Ache")
        self.assertEqual(main.tirar_repetidos(self.buscar(fonte("PCI", {"Link": "1"})), MUNICIPIOS, self.repo), [])


if __name__ == "__main__":
    unittest.main()
