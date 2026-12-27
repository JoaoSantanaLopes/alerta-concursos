import unittest
from types import SimpleNamespace
from unittest.mock import patch
import tests  # noqa: F401  (inclui src no caminho)
import main
from localidades import compilar_municipios
from repository import SQLite

MUNICIPIOS = {"MG": compilar_municipios(["Betim"]), "SP": compilar_municipios(["Santos"])}


AREAS = {"ti": {"radicais": ["sistema"]}, "saude": {"radicais": ["medic"]}}
TI, SAUDE = ({"lugares": {"MG": []}, "incluir_nacional": True, "area": area} for area in AREAS)


def fonte(nome, *itens):
    """Fonte falsa que anota as páginas abertas."""
    def detalhar(c):
        abertas.append(c["Link"])
        if c.get("falha"):
            raise OSError("fora do ar")
        return {**c, "Cargos": cargos[c["Link"]], "Corpo": "texto"}

    abertas = []
    lista = [{"Fonte": nome, "Concurso": "Prefeitura de Betim", "UFs": ["MG"], "Situação": "",
              "Inscrição Até": "04/02/2099", "Cargos": ["Analista de Sistemas"], **i} for i in itens]
    cargos = {c["Link"]: c.pop("Cargos") for c in lista}

    def listar(secao):
        if secao == "fora":
            raise OSError("página fora do ar")
        return lista

    return SimpleNamespace(NOME=nome, secoes=lambda *_: [("única",)], listar=listar, detalhar=detalhar, abertas=abertas)


@patch("main.time.sleep", lambda _: None)
class Busca(unittest.TestCase):
    def setUp(self):
        self.repo = SQLite(":memory:")
        self.pessoas = {"dono": TI}
        self.addCleanup(self.repo.conn.close)

    def rodar(self, *fontes, entrou=None, bloqueou=(), quebrou=None, tempo=60):
        """Uma execução completa. Devolve os links que cada pessoa recebeu e guarda o erro."""
        def enviar(concursos, destino, _):
            if destino == quebrou:
                raise RuntimeError("quebrou no meio")
            enviados = [] if destino in bloqueou else concursos
            recebidos[destino] = [c["Link"] for c in enviados]
            return enviados

        recebidos, self.erro = {}, ""
        self.pessoas.update(entrou or {})
        self.repo.gravar("pessoas", pessoas=self.pessoas)
        cfg = {"dono": "dono", "areas": AREAS, "notificacao": {}}
        with patch.multiple(
            "main", carregar_estados=lambda: {"MG": {}, "SP": {}}, TEMPO_DE_BUSCA=tempo,
            carregar_municipios=MUNICIPIOS.get, enviar=enviar,
            scraper_pci=fontes[0], scraper_ache=fontes[1] if len(fontes) > 1 else fonte("vazia", {"Link": "0", "UFs": ["RJ"]}),
        ):
            try:
                main.executar(cfg, self.repo)
            except RuntimeError as e:
                self.erro = str(e)
        return recebidos

    def test_cada_pessoa_recebe_o_que_pediu_uma_vez(self):
        f = fonte("PCI", {"Link": "1"}, {"Link": "2", "Cargos": ["Médico"]}, {"Link": "3", "Cargos": ["Gari"]})
        self.assertEqual(self.rodar(f, entrou={"ana": SAUDE}), {"dono": ["1"], "ana": ["2"]})
        self.assertEqual(self.rodar(f), {"dono": [], "ana": []})
        self.assertEqual(f.abertas, ["1", "2", "3"])

    def test_quem_entra_depois_recebe_os_abertos_e_ninguem_recebe_de_novo(self):
        f = fonte("PCI", {"Link": "1"})
        self.assertEqual(self.rodar(f), {"dono": ["1"]})
        self.assertEqual(self.rodar(f, entrou={"ana": TI}), {"dono": [], "ana": ["1"]})
        self.assertEqual(self.rodar(f), {"dono": [], "ana": []})
        self.assertEqual(f.abertas, ["1"])

    def test_quem_muda_de_area_recebe_os_abertos_da_nova(self):
        f = fonte("PCI", {"Link": "1", "Cargos": ["Médico"]})
        self.assertEqual(self.rodar(f), {"dono": []})
        self.assertEqual(self.rodar(f, entrou={"dono": SAUDE}), {"dono": ["1"]})
        self.assertEqual(f.abertas, ["1"])

    def test_so_reabre_se_a_listagem_mudar(self):
        gari, analista = {"Link": "1", "Cargos": ["Gari"]}, {"Link": "1", "Cargos": ["Analista de Sistemas"]}
        self.rodar(fonte("PCI", {**gari, "Situação": "Abre em janeiro"}))
        iguais, mudou = fonte("PCI", gari), fonte("PCI", {**analista, "Inscrição Até": "05/02/2099"})
        self.assertEqual(self.rodar(iguais), {"dono": []})
        self.assertEqual(iguais.abertas, [])
        self.assertEqual(self.rodar(mudou), {"dono": ["1"]})
        self.assertEqual(mudou.abertas, ["1"])

    def test_quem_entra_so_por_outro_estado_nao_reabre_este(self):
        f = fonte("PCI", {"Link": "1", "Cargos": ["Médico"]}, {"Link": "2", "UFs": ["SP"], "Concurso": "Prefeitura de Santos"})
        self.rodar(f)
        self.assertEqual(self.rodar(f, entrou={"bia": {**TI, "lugares": {"SP": []}}}), {"dono": [], "bia": ["2"]})
        self.assertEqual(f.abertas, ["1", "2"])

    def test_area_propria_pausa_e_cadastro_incompleto(self):
        f = fonte("PCI", {"Link": "1", "Cargos": ["Gari"]})
        incompleta = {"cadastro": {"passo": "area", "lugares": {}}}
        entrou = {"ana": {**TI, "area": {"radicais": ["gari"]}}, "bia": {**TI, "pausado": True}, "caio": incompleta}
        self.assertEqual(self.rodar(f, entrou=entrou), {"dono": [], "ana": ["1"]})

    def test_salario_minimo(self):
        f = fonte("PCI", {"Link": "1", "Salário Até": "R$ 2.000,00"}, {"Link": "2", "Salário Até": "R$ 9.000,00"},
                  {"Link": "3", "Salário Até": "R$ 9.000,00", "Cargos": ["Analista de Sistemas - R$ 2.000,00"]})
        self.assertEqual(self.rodar(f, entrou={"dono": {**TI, "salario_minimo": 3000}}), {"dono": ["2"]})
        self.assertEqual(f.abertas, ["2", "3"])
        self.assertEqual(self.rodar(f, entrou={"dono": TI}), {"dono": ["3", "1"]})
        self.assertEqual(f.abertas, ["2", "3", "1"])

    def test_ninguem_cadastrado_e_erro(self):
        self.pessoas = {}
        self.rodar(fonte("PCI"))
        self.assertIn("ninguém cadastrado", self.erro)

    def test_erro_no_meio_nao_repete_o_que_ja_foi_enviado(self):
        f = fonte("PCI", {"Link": "1"})
        self.assertEqual(self.rodar(f, entrou={"ana": TI}, quebrou="ana"), {"dono": ["1"]})
        self.assertIn("quebrou", self.erro)
        self.assertEqual(self.rodar(f), {"dono": [], "ana": ["1"]})
        self.assertEqual(f.abertas, ["1"])

    def test_falha_com_uma_pessoa_nao_afeta_a_outra(self):
        f = fonte("PCI", {"Link": "1"})
        self.assertEqual(self.rodar(f, entrou={"ana": TI}, bloqueou=["ana"]), {"dono": ["1"], "ana": []})
        self.assertEqual(self.rodar(f), {"dono": [], "ana": ["1"]})
        self.assertEqual(f.abertas, ["1"])

    def test_nao_abre_estado_que_ninguem_pediu(self):
        f = fonte("PCI", {"Link": "1", "UFs": ["RJ"]})
        self.rodar(f)
        self.assertEqual(f.abertas, [])

    def test_pagina_com_erro_e_tentada_de_novo(self):
        f = fonte("PCI", {"Link": "1", "falha": True})
        self.rodar(f)
        self.rodar(f)
        self.assertEqual(f.abertas, ["1", "1"])

    def test_repetido_entre_fontes_sai_uma_vez_por_pessoa(self):
        pci, ache = fonte("PCI", {"Link": "1"}, {"Link": "2"}), fonte("Ache", {"Link": "3"})
        self.assertEqual(self.rodar(pci, ache), {"dono": ["1", "2"]})
        self.assertEqual(self.rodar(pci, ache, entrou={"ana": TI}), {"dono": [], "ana": ["1", "2"]})

    def test_repetido_de_execucao_anterior(self):
        fora = fonte("PCI", {"Link": "0", "UFs": ["RJ"]})
        self.assertEqual(self.rodar(fora, fonte("Ache", {"Link": "3"})), {"dono": ["3"]})
        self.assertEqual(self.rodar(fonte("PCI", {"Link": "1"})), {"dono": []})

    def test_site_ilegivel_e_erro(self):
        ruins = {
            "listagem vazia": [],
            "só 0 de 5": [{"Link": str(n), "falha": True} for n in range(5)],
            "só 2 de 6": [{"Link": str(n), "Inscrição Até": "-" if n > 1 else "04/02/2099"} for n in range(6)],
        }
        for erro, itens in ruins.items():
            with self.subTest(erro):
                recebidos = self.rodar(fonte("PCI", *itens))
                self.assertIn(erro, self.erro)
                self.assertEqual(len(recebidos["dono"]), 6 if "6" in erro else 0)

    def test_pagina_fora_do_ar_nao_perde_as_outras(self):
        f = fonte("PCI", {"Link": "1"})
        f.secoes = lambda *_: [("fora",), ("única",)]
        self.assertEqual(self.rodar(f), {"dono": ["1"]})
        self.assertEqual(self.erro, "PCI, página fora: página fora do ar")

    def test_sem_tempo_deixa_para_a_proxima(self):
        f = fonte("PCI", {"Link": "1"}, {"Link": "2"})
        self.assertEqual(self.rodar(f, tempo=-1), {"dono": []})
        self.assertIn("2 notícia(s) ficaram", self.erro)
        self.assertEqual(self.rodar(f), {"dono": ["1", "2"]})

    def test_falha_vira_aviso_para_o_dono(self):
        cfg = {"dono": "dono", "notificacao": {"canal": "telegram"}, "banco": {"tipo": "sqlite", "caminho": ":memory:"}}
        with patch("main.carregar_config", return_value=cfg), patch("notificar._telegram") as telegram, \
                patch("main.executar", side_effect=OSError("<IBGE>")), self.assertRaises(OSError):
            main.main()
        texto, destino = telegram.call_args[0]
        self.assertEqual(destino, "dono")
        self.assertIn("&lt;IBGE&gt;", texto)


if __name__ == "__main__":
    unittest.main()
