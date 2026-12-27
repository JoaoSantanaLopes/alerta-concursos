"""Histórico dos concursos enviados e descartados, identificados pelo link."""
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone


class SQLite:
    def __init__(self, caminho: str):
        os.makedirs(os.path.dirname(caminho) or ".", exist_ok=True)
        self.conn = sqlite3.connect(caminho, isolation_level=None)
        self.conn.execute("CREATE TABLE IF NOT EXISTS historico (link TEXT PRIMARY KEY, registro TEXT)")

    def ler(self, link: str) -> dict | None:
        linha = self.conn.execute("SELECT registro FROM historico WHERE link = ?", (link,)).fetchone()
        return json.loads(linha[0]) if linha else None

    def gravar(self, link: str, **registro) -> None:
        self.conn.execute("REPLACE INTO historico VALUES (?, ?)", (link, json.dumps(registro)))


class Dynamo:
    """A tabela deve existir, com 'link' (String) como chave de partição."""

    def __init__(self, tabela: str, regiao: str | None = None):
        import boto3
        self.tabela = boto3.resource("dynamodb", region_name=regiao).Table(tabela)

    def ler(self, link: str) -> dict | None:
        return self.tabela.get_item(Key={"link": link}).get("Item")

    def gravar(self, link: str, **registro) -> None:
        self.tabela.put_item(Item={"link": link, **registro})


def ja_visto(registro: dict | None, filtro: str) -> bool:
    """
    Enviado vale para sempre. Descartado vale por 7 dias, porque retificações podem
    incluir cargos, e só enquanto as preferências ('filtro') não mudarem.
    """
    if not registro or "descartado_em" not in registro:
        return bool(registro)
    idade = datetime.now(timezone.utc) - datetime.fromisoformat(registro["descartado_em"])
    return registro["filtro"] == filtro and idade < timedelta(days=7)
