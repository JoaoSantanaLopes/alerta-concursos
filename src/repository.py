"""Banco: as notícias já lidas, pelo link e com quem já recebeu cada uma, e as pessoas."""
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone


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


def lido_ha_pouco(registro: dict, filtro: str) -> bool:
    """
    A leitura vale por 7 dias, porque retificações podem incluir cargos, e só enquanto
    as pessoas e as preferências delas ('filtro') não mudarem.
    """
    if registro.get("filtro") != filtro or "lido_em" not in registro:
        return False
    return datetime.now(timezone.utc) - datetime.fromisoformat(registro["lido_em"]) < timedelta(days=7)
