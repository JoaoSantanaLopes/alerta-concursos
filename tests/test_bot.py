import json
import os
import unittest
from unittest.mock import patch
import tests  # noqa: F401  (inclui src no caminho)
import bot
import main
from repository import SQLite

AREAS = {"TI": {"radicais": ["sistema"]}}
CIDADES = {f"{nome} - {uf}": {"municipio-nome": nome, "UF-sigla": uf, "UF-nome": estado, "regiao-imediata-id": regiao}
           for nome, uf, estado, regiao in [
               ("Belo Horizonte", "MG", "Minas Gerais", 1), ("Betim", "MG", "Minas Gerais", 1),
               ("Santa Luzia", "MG", "Minas Gerais", 1), ("Uberaba", "MG", "Minas Gerais", 2),
               ("Santa Luzia", "PB", "Paraíba", 3), ("São Paulo", "SP", "São Paulo", 4)]}
SO_BETIM, REGIAO, ESTADO = "Só Betim", "Betim e região (3 cidades)", "Estado inteiro (MG)"


@patch.dict(os.environ, {"BOT_TOKEN": "x", "CHAT_ID": "1", "CONVITE": "segredo"})
@patch("localidades.carregar_cidades", lambda: CIDADES)
class Bot(unittest.TestCase):
    def setUp(self):
        self.repo = SQLite(":memory:")
        self.addCleanup(self.repo.conn.close)

    def dizer(self, *textos, id_=7):
        """Manda as mensagens e devolve a última resposta, com os botões."""
        with patch("bot._telegram") as telegram:
            for texto in textos:
                bot.atender({"message": {"chat": {"id": id_, "type": "private"}, "text": texto}}, AREAS, self.repo)
        texto, destino, *opcoes = telegram.call_args[0]
        self.assertEqual(destino, str(id_))
        return texto, opcoes[0] if opcoes else None

    def pessoa(self, id_="7"):
        return self.repo.ler("pessoas").get("pessoas", {}).get(id_)

    def test_cadastro_completo(self):
        self.assertEqual(self.dizer("/start segredo"), (bot.PERGUNTAS["area"], ["TI"]))
        self.assertEqual(self.dizer("ti"), (bot.PERGUNTAS["lugares"], None))
        texto, opcoes = self.dizer("betim")
        self.assertIn("Betim - MG", texto)
        self.assertEqual(opcoes, [SO_BETIM, REGIAO, ESTADO])
        texto, opcoes = self.dizer(REGIAO)
        self.assertIn("MG: Betim, Belo Horizonte, Santa Luzia", texto)
        self.assertEqual(opcoes, ["Pronto"])
        self.assertIn("SP: estado inteiro", self.dizer("Estado inteiro (SP)")[0])
        self.assertEqual(self.dizer("Pronto"), (bot.PERGUNTAS["incluir_nacional"], ["Sim", "Não"]))
        self.assertEqual(self.dizer("Não"), (bot.PERGUNTAS["salario_minimo"],
                                             ["Qualquer um", "R$ 2.000", "R$ 3.000", "R$ 5.000"]))
        self.assertIn("A partir de R$ 3.000", self.dizer("R$ 3.000")[0])
        self.assertEqual(self.pessoa(), {"area": "TI", "incluir_nacional": False, "salario_minimo": 3000, "pausado": False,
                                         "lugares": {"MG": ["Betim", "Belo Horizonte", "Santa Luzia"], "SP": []}})
        self.assertEqual(self.dizer("oi")[0], bot.AJUDA)

    def test_convite(self):
        for texto in ("/start", "/start errado", "oi", "/sair", ""):
            self.assertIn("convite", self.dizer(texto)[0])
        self.assertIsNone(self.pessoa())

    def test_resposta_errada_repete_a_pergunta(self):
        self.dizer("/start segredo")
        texto, opcoes = self.dizer("")
        self.assertIn("Não entendi", texto)
        self.assertEqual(opcoes, ["TI"])
        self.dizer("enferm, RH")
        self.assertIn("&lt;b&gt;", self.dizer("<b>")[0])
        self.assertIn("Não achei", self.dizer("Pronto")[0])
        self.assertIn("Não achei", self.dizer("Estado inteiro (XX)")[0])
        self.dizer("Betim")
        self.assertEqual(self.dizer("Uberaba")[1], [SO_BETIM, REGIAO, ESTADO])
        self.dizer(ESTADO, "pronto")
        self.assertEqual(self.dizer("talvez"), ("Responda Sim ou Não.", ["Sim", "Não"]))
        self.dizer("sim")
        for texto in ("pouco", "300", "3.5", "99999999"):
            self.assertIn("valor por mês", self.dizer(texto)[0])
        texto = self.dizer("qualquer um")[0]
        self.assertIn("enferm, RH", texto)
        self.assertIn("Qualquer salário", texto)
        self.assertEqual(self.pessoa()["area"], {"radicais": ["enferm"], "siglas": ["RH"]})

    def test_escolha_da_cidade(self):
        self.dizer("/start segredo", "TI")
        for texto, opcoes in {"santa luzia": ["Santa Luzia - MG", "Santa Luzia - PB"], "Santa Luzia/PB":
                              ["Só Santa Luzia", "Estado inteiro (PB)"], "Uberada": ["Uberaba - MG"],
                              "são paulo": ["Só São Paulo", "Estado inteiro (SP)"], "Minas Gerais": [ESTADO],
                              "sp": ["Estado inteiro (SP)"]}.items():
            with self.subTest(texto):
                self.dizer("/preferencias", "TI")
                self.assertEqual(self.dizer(texto)[1], opcoes)

    def test_soma_dos_lugares(self):
        self.dizer("/start segredo", "TI")
        for textos, esperado in [
            (["Betim", SO_BETIM, "Uberaba", "Só Uberaba", "Betim", SO_BETIM], {"MG": ["Betim", "Uberaba"]}),
            (["Betim", SO_BETIM, "MG", ESTADO], {"MG": []}),
            ([ESTADO, "Betim", SO_BETIM], {"MG": []}),
            (["Betim", REGIAO, "Estado inteiro (PB)"], {"MG": ["Betim", "Belo Horizonte", "Santa Luzia"], "PB": []}),
        ]:
            with self.subTest(textos):
                self.dizer("/preferencias", "TI", *textos, "pronto", "sim", "3000")
                self.assertEqual(self.pessoa()["lugares"], esperado)
        self.dizer("/preferencias", "TI", *(f"Estado inteiro ({uf})" for uf in ("RJ", "SP", "BA", "PR", "SC")), "Betim")
        self.assertIn("até 5", self.dizer(SO_BETIM)[0])
        self.assertEqual(self.dizer("Estado inteiro (SC)")[1], ["Pronto"])

    def test_sem_o_ibge_da_para_tentar_de_novo(self):
        self.dizer("/start segredo", "TI")
        with patch("localidades.carregar_cidades", side_effect=OSError):
            self.assertIn("Mande de novo", self.dizer("Betim")[0])
        self.assertEqual(self.dizer("Betim")[1], [SO_BETIM, REGIAO, ESTADO])

    def test_comandos(self):
        self.dizer("/start segredo", "TI", "Estado inteiro (SP)", "pronto", "sim", "qualquer um", "/pausar")
        self.assertTrue(self.pessoa()["pausado"])
        self.dizer("/voltar")
        self.assertFalse(self.pessoa()["pausado"])
        # As preferências antigas valem até a última resposta.
        self.dizer("/preferencias", "enferm", ESTADO, "pronto")
        self.assertEqual((self.pessoa()["area"], self.pessoa()["lugares"]), ("TI", {"SP": []}))
        self.dizer("não", "2000")
        self.assertEqual(self.pessoa()["lugares"], {"MG": []})
        self.dizer("/start segredo", id_=8)
        self.dizer("/sair")
        self.assertIsNone(self.pessoa())
        self.assertIsNotNone(self.pessoa("8"))

    def test_muda_so_o_salario(self):
        self.dizer("/start segredo")
        self.assertIn("Antes, responda", self.dizer("/salario")[0])
        self.dizer("TI", ESTADO, "pronto", "sim", "qualquer um", "/pausar")
        antes = self.pessoa()
        for texto, valor in {"3000": 3000, "R$ 3.000,00": 3000, "3,5 mil": 3500, "3.5 mil": 3500, "4mil": 4000,
                             "10.000 reais": 10000, "Qualquer um": 0}.items():
            with self.subTest(texto):
                self.dizer("/salario", texto)
                self.assertEqual(self.pessoa(), {**antes, "salario_minimo": valor})

    def test_quem_bloqueia_fica_pausado(self):
        self.dizer("/start segredo")
        bot.atender({"my_chat_member": {"chat": {"id": 7, "type": "private"}, "new_chat_member": {"status": "kicked"}}},
                    AREAS, self.repo)
        self.assertTrue(self.pessoa()["pausado"])

    def test_chamada_que_nao_e_do_telegram(self):
        corpo = json.dumps({"message": {"chat": {"id": 7, "type": "private"}, "text": "/start segredo"}})
        cfg = {"areas": AREAS, "banco": {"tipo": "sqlite", "caminho": ""}}
        with patch("main.carregar_config", return_value=cfg), patch("main.SQLite", return_value=self.repo), \
                patch("main.executar") as executar, patch("bot._telegram") as telegram:
            for headers, esperado in [({}, 403), ({"x-telegram-bot-api-secret-token": "falso"}, 403),
                                      ({"x-telegram-bot-api-secret-token": bot.segredo()}, 200)]:
                telegram.reset_mock()
                resposta = main.main({"requestContext": {}, "headers": headers, "body": corpo})
                self.assertEqual((resposta["statusCode"], telegram.called), (esperado, esperado == 200))
            headers = {"x-telegram-bot-api-secret-token": bot.segredo()}
            self.assertEqual(main.main({"requestContext": {}, "headers": headers, "body": "{"})["statusCode"], 200)
            executar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
