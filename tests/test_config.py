import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import tests  # noqa: F401  (inclui src no caminho)
from config import carregar_config, conferir_cidades
from localidades import compilar_municipios

YAML = """
regiao: {{ufs: {ufs}, cidades: todas, incluir_nacional: true}}
area: {{}}
notificacao: {{canal: {canal}}}
"""


@patch("config.load_dotenv", lambda: None)
class Configuracao(unittest.TestCase):
    def carregar(self, ufs="[MG]", canal="telegram", env={"BOT_TOKEN": "x", "CHAT_ID": "x"}):
        with tempfile.TemporaryDirectory() as pasta, patch.dict(os.environ, env, clear=True):
            arquivo = Path(pasta) / "config.yaml"
            arquivo.write_text(YAML.format(ufs=ufs, canal=canal), encoding="utf-8")
            return carregar_config(["MG", "RJ"], arquivo)

    def test_todos_e_todas(self):
        [pessoa] = self.carregar(ufs="todos")["pessoas"]
        self.assertEqual((pessoa["ufs"], pessoa["cidades"]), (["MG", "RJ"], []))

    def test_erros_dizem_o_que_corrigir(self):
        for erro, args in {"XX": {"ufs": "[MG, XX]"}, "telegram": {"canal": "fax"},
                           "CHAT_ID": {"env": {"BOT_TOKEN": "x"}}}.items():
            with self.subTest(erro), self.assertRaisesRegex(ValueError, erro):
                self.carregar(**args)

    def test_cidade_errada(self):
        municipios = {"MG": compilar_municipios(["Betim", "Florestal"])}
        conferir_cidades([{"ufs": ["MG"], "cidades": ["betim", "Florestal"]}], municipios)
        with self.assertRaisesRegex(ValueError, "Betin"):
            conferir_cidades([{"ufs": ["MG"], "cidades": ["Betin", "Florestal"]}], municipios)


if __name__ == "__main__":
    unittest.main()
