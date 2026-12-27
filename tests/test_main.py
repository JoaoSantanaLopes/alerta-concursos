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
    return SimpleNamespace(NOME=nome, listar=lambda *_: lista, detalhar=detalhar, abertas=abertas)


@patch("main.time.sleep", lambda _: None)
class Busca(unittest.TestCase):
    def setUp(self):
        self.repo = SQLite(":memory:")
        self.addCleanup(self.repo.conn.close)

    def buscar(self, f, radical="sistema"):
        return main.buscar_novos(f, [], [pessoa(radical)], MUNICIPIOS, self.repo)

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
        with self.assertRaises(RuntimeError):
            self.buscar(fonte("A"))
        with self.assertRaises(RuntimeError):
            self.buscar(fonte("A", *({"Link": str(n), "falha": True} for n in range(5))))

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
