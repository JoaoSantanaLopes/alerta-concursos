"""Banco: as notícias já lidas, pelo link e com quem já recebeu cada uma, e as pessoas."""
import base64
import hashlib
import json
import os
import sqlite3
import zlib


class SQLite:
    def __init__(self, caminho: str):
        os.makedirs(os.path.dirname(caminho) or ".", exist_ok=True)
        self.conn = sqlite3.connect(caminho, isolation_level=None)
        self.conn.execute("CREATE TABLE IF NOT EXISTS historico (link TEXT PRIMARY KEY, registro TEXT)")

    def ler(self, link: str) -> dict:
        linha = self.conn.execute("SELECT registro FROM historico WHERE link = ?", (link,)).fetchone()
        return json.loads(linha[0]) if linha else {}

    def gravar(self, link: str, **registro) -> None:
        self.conn.execute("REPLACE INTO historico VALUES (?, ?)", (link, json.dumps(registro)))


class Dynamo:
    """A tabela deve existir, com 'link' (String) como chave de partição."""

    def __init__(self, tabela: str, regiao: str | None = None):
        import boto3
        self.tabela = boto3.resource("dynamodb", region_name=regiao).Table(tabela)

    def ler(self, link: str) -> dict:
        return self.tabela.get_item(Key={"link": link}).get("Item", {})

    def gravar(self, link: str, **registro) -> None:
        self.tabela.put_item(Item={"link": link, **registro})


# Mude quando melhorar a leitura das páginas, para que todas sejam lidas de novo.
VERSAO_DA_LEITURA = 1


def assinar(concurso: dict) -> str:
    """Muda quando a listagem do site mostra outro prazo, vagas, salário, nível ou título."""
    # O estado depende de quem está cadastrado, e a situação muda só por as inscrições abrirem.
    campos = {campo: valor for campo, valor in concurso.items() if campo not in ("UFs", "Situação")}
    return hashlib.md5(json.dumps([VERSAO_DA_LEITURA, campos], sort_keys=True).encode()).hexdigest()


def compactar(pagina: dict) -> str:
    return base64.b64encode(zlib.compress(json.dumps(pagina, ensure_ascii=False).encode())).decode()


def descompactar(texto: str) -> dict:
    return json.loads(zlib.decompress(base64.b64decode(texto)))
