import unittest
from datetime import date, timedelta
import tests  # noqa: F401  (inclui src no caminho)
from filtros import (
    FORA, INDETERMINADO, NA_REGIAO, ainda_aberto, cargos_da_area, chave, resolver_regiao,
)
from localidades import compilar_municipios

TI = {"radicais": ["informat", "sistema"], "siglas": ["ti"], "exclusoes": ["sistema unico de saude"]}
MUNICIPIOS = {
    "MG": compilar_municipios(["Belo Horizonte", "Betim", "Uberaba", "Florestal", "Datas"]),
    "RJ": compilar_municipios(["Rio de Janeiro", "Niterói"]),
}


def pessoa(ufs, cidades=(), nacional=True):
    return {"ufs": ufs, "cidades": cidades, "incluir_nacional": nacional, "area": TI}


def concurso(titulo, ufs, prazo="-", situacao=""):
    return {"Concurso": titulo, "UFs": ufs, "Inscrição Até": prazo, "Situação": situacao}


class Filtros(unittest.TestCase):
    def test_regiao(self):
        mg, rj = pessoa(["MG"]), pessoa(["RJ"])
        so_betim = pessoa(["MG", "RJ"], ["betim"])
        for titulo, ufs, quem, esperado in [
            ("Prefeitura de Niterói-RJ", ["RJ"], rj, NA_REGIAO),
            ("Prefeitura de Niterói-RJ", ["RJ"], mg, FORA),
            ("Concurso UFRJ", ["RJ"], mg, FORA),
            ("Prefeitura de Betim-MG", ["MG"], so_betim, NA_REGIAO),
            ("Prefeitura de Uberaba-MG", ["MG"], so_betim, FORA),
            ("Prefeitura de Niterói-RJ", ["RJ"], so_betim, NA_REGIAO),
            ("Concurso UFMG", ["MG"], so_betim, INDETERMINADO),
            ("Concurso CGU", [], mg, INDETERMINADO),
            ("Concurso CGU", [], pessoa(["MG"], nacional=False), FORA),
            ("Veja as datas", ["MG"], mg, INDETERMINADO),
            ("Engenharia Florestal", ["MG"], mg, INDETERMINADO),
            ("Prefeitura de Florestal", ["MG"], pessoa(["MG"], ["Florestal"]), NA_REGIAO),
        ]:
            with self.subTest(titulo=titulo, quem=quem):
                self.assertEqual(resolver_regiao(concurso(titulo, ufs), titulo, quem, MUNICIPIOS), esperado)

    def test_area(self):
        cargos = ["Analista de Sistemas", "Analista de TI", "Tiago", "Médico do Sistema Único de Saúde"]
        self.assertEqual(cargos_da_area(cargos, TI), cargos[:2])
        self.assertEqual(cargos_da_area(cargos[:1], {**TI, "exclusoes": []}), cargos[:1])

    def test_prazo(self):
        hoje = date.today()
        self.assertTrue(ainda_aberto(concurso("x", [], f"{hoje:%d/%m/%Y}")))
        self.assertFalse(ainda_aberto(concurso("x", [], f"{hoje - timedelta(days=1):%d/%m/%Y}")))
        self.assertTrue(ainda_aberto(concurso("x", [])))
        self.assertFalse(ainda_aberto(concurso("x", [], situacao="Concurso é Suspenso")))

    def test_mesmo_concurso_nas_duas_fontes(self):
        for pci, ache, ufs in [
            ("Prefeitura de Betim", "Concurso Betim-MG 2027: Prefeitura abre vagas", ["MG"]),
            ("CRF/MG - Conselho Regional de Farmácia", "Concurso CRF-MG 2026: Sai edital", ["MG"]),
            ("IF Sudeste MG - Instituto Federal", "Concurso IF-Sudeste MG 2027 é aberto", ["MG"]),
            ("CONFEF - Conselho Federal", "Concurso CONFEF: Sai edital", []),
        ]:
            with self.subTest(pci):
                a, b = (chave(concurso(t, ufs, "04/02/2027"), MUNICIPIOS) for t in (pci, ache))
                self.assertIsNotNone(a)
                self.assertEqual(a, b)
                self.assertNotEqual(a, chave(concurso(pci, ufs, "05/02/2027"), MUNICIPIOS))
                self.assertIsNone(chave(concurso(pci, ufs), MUNICIPIOS))


if __name__ == "__main__":
    unittest.main()
