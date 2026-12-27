import json
import os
import unittest
from unittest.mock import patch
import tests  # noqa: F401  (inclui src no caminho)
import bot
import main
from localidades import compilar_municipios
from repository import SQLite

AREAS = {"TI": {"radicais": ["sistema"]}}
MUNICIPIOS = {"MG": compilar_municipios(["Belo Horizonte", "Betim"]), "SP": compilar_municipios(["Santos"])}


@patch.dict(os.environ, {"BOT_TOKEN": "x", "CHAT_ID": "1", "CONVITE": "segredo"})
@patch("bot.carregar_municipios", MUNICIPIOS.get)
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
        self.assertEqual(self.dizer("ti")[0], bot.PERGUNTAS["ufs"])
        self.assertEqual(self.dizer("mg e sp")[0], bot.PERGUNTAS["cidades"])
        self.assertEqual(self.dizer("Betim, belo horizonte"), (bot.PERGUNTAS["incluir_nacional"], ["Sim", "Não"]))
        self.assertIn("próximo domingo", self.dizer("Não")[0])
        self.assertEqual(self.pessoa(), {"area": "TI", "ufs": ["MG", "SP"], "cidades": ["Betim", "belo horizonte"],
                                         "incluir_nacional": False, "pausado": False})
        self.assertEqual(self.dizer("oi")[0], bot.AJUDA)

    def test_convite(self):
        for texto in ("/start", "/start errado", "oi", "/sair", ""):
            self.assertIn("convite", self.dizer(texto)[0])
        self.assertIsNone(self.pessoa())

    def test_resposta_errada_repete_a_pergunta(self):
        self.dizer("/start segredo")
        self.assertIn("Não entendi", self.dizer("")[0])
        self.dizer("enferm, RH")
        self.assertEqual(self.pessoa()["area"], {"radicais": ["enferm"], "siglas": ["RH"]})
        self.assertIn("MINAS", self.dizer("Minas")[0])
        self.assertIn("até 5", self.dizer("MG SP RJ ES BA PR")[0])
        self.dizer("MG")
        self.assertIn("Santos, &lt;b&gt;", self.dizer("Betim, Santos, <b>")[0])
        self.dizer("todas")
        self.assertIn("Sim ou Não", self.dizer("talvez")[0])
        self.assertEqual(self.pessoa()["passo"], "incluir_nacional")
        self.assertIn("enferm, RH", self.dizer("sim")[0])

    def test_comandos(self):
        self.dizer("/start segredo", "TI", "MG, SP, MG", "todas", "sim")
        self.assertEqual(self.pessoa()["ufs"], ["MG", "SP"])
        self.dizer("/pausar")
        self.assertTrue(self.pessoa()["pausado"])
        self.dizer("/voltar")
        self.assertFalse(self.pessoa()["pausado"])
        self.dizer("/preferencias", "TI", "MG", "Betim", "não")
        self.assertEqual((self.pessoa()["ufs"], self.pessoa()["cidades"]), (["MG"], ["Betim"]))
        self.dizer("/start segredo", id_=8)
        self.dizer("/sair")
        self.assertIsNone(self.pessoa())
        self.assertIsNotNone(self.pessoa("8"))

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
