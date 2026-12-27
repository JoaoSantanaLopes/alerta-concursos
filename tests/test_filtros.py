import unittest
from datetime import date, timedelta
from pathlib import Path
import yaml
import tests  # noqa: F401  (inclui src no caminho)
from filtros import (
    FORA, INDETERMINADO, NA_REGIAO, aceita_local, ainda_aberto, cargos_da_area, chave,
    descrever_salario, paga_pouco, resolver_regiao,
)
from localidades import compilar_municipios

AREAS = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))["areas"]
TI = AREAS["TI"]
MUNICIPIOS = {
    "MG": compilar_municipios(["Belo Horizonte", "Betim", "Uberaba", "Florestal", "Datas", "João Pinheiro"]),
    "RJ": compilar_municipios(["Rio de Janeiro", "Niterói"]),
}


def pessoa(lugares, nacional=True):
    return {"lugares": lugares, "incluir_nacional": nacional, "area": TI}


def concurso(titulo, ufs, prazo="-", situacao=""):
    return {"Concurso": titulo, "UFs": ufs, "Inscrição Até": prazo, "Situação": situacao}


class Filtros(unittest.TestCase):
    def test_regiao(self):
        mg, rj = pessoa({"MG": []}), pessoa({"RJ": []})
        so_betim = pessoa({"MG": ["Betim"], "RJ": []})
        for titulo, ufs, quem, esperado in [
            ("Prefeitura de Niterói-RJ", ["RJ"], rj, NA_REGIAO),
            ("Prefeitura de Niterói-RJ", ["RJ"], mg, FORA),
            ("Concurso UFRJ", ["RJ"], mg, FORA),
            ("Prefeitura de Betim-MG", ["MG"], so_betim, NA_REGIAO),
            ("Prefeitura de Uberaba-MG", ["MG"], so_betim, FORA),
            ("Prefeitura de Niterói-RJ", ["RJ"], so_betim, NA_REGIAO),
            ("Concurso UFMG", ["MG"], so_betim, INDETERMINADO),
            ("Concurso CGU", [], mg, INDETERMINADO),
            ("Concurso CGU", [], pessoa({"MG": []}, nacional=False), FORA),
            ("Veja as datas", ["MG"], mg, INDETERMINADO),
            ("Engenharia Florestal", ["MG"], mg, INDETERMINADO),
            ("FJP - Fundação João Pinheiro", ["MG"], so_betim, INDETERMINADO),
            ("Prefeitura de João Pinheiro", ["MG"], so_betim, FORA),
            ("Prefeitura de Florestal", ["MG"], pessoa({"MG": ["Florestal"]}), NA_REGIAO),
        ]:
            with self.subTest(titulo=titulo, quem=quem):
                self.assertEqual(resolver_regiao(concurso(titulo, ufs), titulo, quem, MUNICIPIOS), esperado)

    def test_area(self):
        sim = ["Analista de Sistemas", "Analista de Sistemas - Natal", "Analista de TI", "Técnico em Redes",
               "Analista de Dados", "Professor de Inteligência Artificial", "Jogos Digitais",
               "Tecnologia da Informação", "Professor de Tecnologia (2 vagas)", "Suporte Técnico",
               "Infraestrutura de TI", "Sistemas Operacionais", "Sistemas de Informação", "Programador"]
        nao = ["Tiago", "Médico do Sistema Único de Saúde", "Sistemas Agroflorestais", "Sistema Vestibular",
               "Tecnologia de Alimentos", "Tecnologias Assistivas", "Tecnólogo em Agroecologia",
               "Rede de Proteção", "Aldeia Cristo Redentor", "Suporte Pedagógico", "Programa Bolsa Família",
               "Professor do Ensino Básico, Técnico e Tecnológico - Física",
               "Instituto Federal de Educação, Ciência e Tecnologia de Minas Gerais"]
        self.assertEqual(cargos_da_area(sim + nao, TI), sim)

    def test_areas_prontas(self):
        for area, sim, nao in [
            ("Administrativo", ["Secretário(a) Escolar", "Atendente Geral", "Assistente em Administração"],
             ["Atendente de Farmácia", "Motorista - Secretaria de Saúde"]),
            ("Contabilidade e Fiscal", ["Fiscal", "Fiscal de Rendas", "Técnico Contábil"],
             ["Fiscal de Obras", "Fiscal Sanitário"]),
            ("Direito", ["Advogado", "Procurador Municipal"], ["Psicólogo da Defensoria", "Direitos Humanos"]),
            ("Educação Infantil e Pedagogia", ["Pedagogo", "PEB I", "Monitor de Creche", "Cuidador Escolar"],
             ["PEB II - Artes", "Educador(a) Físico(a)", "Monitor de Transporte Escolar", "Cuidador de Idosos"]),
            ("Medicina", ["Médico(a)", "Pediatra", "Clínica Médica"], ["Médico(a) Veterinário(a)", "Odontopediatra"]),
        ]:
            with self.subTest(area):
                self.assertEqual(cargos_da_area(sim + nao, AREAS[area]), sim)

    def test_area_com_listas_vazias(self):
        area = {"radicais": ["enferm"], "siglas": [], "ambiguas": None}
        self.assertEqual(cargos_da_area(["Enfermeiro", "Médico"], area), ["Enfermeiro"])

    def test_palavra_digitada_nao_vira_regex(self):
        self.assertEqual(cargos_da_area(["Médico", "Técnico (a)"], {"radicais": [".*", "(a"]}), [])
        self.assertEqual(cargos_da_area(["Analista de RH"], {"siglas": ["RH"]}), ["Analista de RH"])

    def test_local_do_cargo(self):
        for cargo, esperado in {
            "Informática (Manaus-AM) (3 vagas)": False,
            "Informática - Brasília/DF": False,
            "Analista em Rio Grande/RS (1 vaga)": False,
            "Computação/Sistemas de Computação (SC)": True,
            "Analista de TI: 2 vagas CR/AC": True,
            "Informática, das 8h am às 5h pm": True,
            "Analista: Caldas/MG, Resende/RJ": True,
            "Direito: 25 imediatas (15 AC, 2 PcD, 1 PI)": True,
            "Analista de TI": True,
        }.items():
            with self.subTest(cargo):
                self.assertEqual(aceita_local(cargo, ["MG"]), esperado)

    def test_salario(self):
        corpo = "Remuneração de R$ 1.622,41 a R$ 8.628,87. Taxas de R$ 50,00 a R$ 90,00."
        edital = {"Corpo": corpo, "Salário Até": "R$ 8.628,87"}
        com_valor = "Técnico em Informática - R$ 3.809,85"
        for dados, cargos, esperado in [
            (edital, [com_valor], "R$ 3.809,85"),
            (edital, [com_valor, "Analista"], "R$ 3.809,85 (de parte dos cargos)"),
            (edital, ["Técnico, taxa de R$ 90,00"], "R$ 1.622,41 a R$ 8.628,87 (faixa do edital)"),
            ({**edital, "Corpo": ""}, ["Técnico"], "até R$ 8.628,87 (maior do edital)"),
            ({"Corpo": corpo}, ["Técnico"], "-"),
            (edital, ["Professor: R$ 23,22 por hora-aula"], "R$ 23,22 por hora-aula"),
            ({"Corpo": "", "Salário Até": "R$ 23,22 por hora-aula"}, ["Professor"],
             "até R$ 23,22 por hora-aula (maior do edital)"),
            (edital, ["Técnico, R$ 3242,00"], "R$ 3242,00"),
        ]:
            with self.subTest(esperado):
                self.assertEqual(descrever_salario(dados, cargos), esperado)

    def test_salario_minimo(self):
        for maior, cargo, esperado in [
            ("R$ 2.800,00", "", True),
            ("R$ 3.000,00", "", False),
            ("-", "", False),
            ("R$ 8.628,87", "Técnico", False),
            ("R$ 8.628,87", "Técnico - R$ 1.622,41", True),
            ("R$ 2.072,81", "Analista - R$ 4.748,00", False),
            ("R$ 8.628,87", "Técnico, de R$ 1.622,41 a R$ 3.500,00", False),
            ("R$ 23,22 por hora-aula", "", False),
            ("R$ 8.628,87", "Professor - R$ 23,22 por hora-aula", False),
        ]:
            with self.subTest(maior=maior, cargo=cargo):
                self.assertEqual(paga_pouco({"Salário Até": maior}, {"salario_minimo": 3000}, cargo), esperado)
                self.assertFalse(paga_pouco({"Salário Até": maior}, {}, cargo))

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
