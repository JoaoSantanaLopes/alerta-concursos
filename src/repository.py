"""
Camada de persistência.
Recebe preferências e credenciais via Config.
"""
import os
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from config import BancoConfig, DynamoConfig, PostgresCredentials


class Repository(ABC):
    @abstractmethod
    def ja_notificado(self, link: str) -> bool:
        pass

    @abstractmethod
    def salvar(self, link: str, concurso: str) -> None:
        pass

    @abstractmethod
    def fechar(self) -> None:
        pass


class SQLiteRepository(Repository):
    def __init__(self, caminho: str):
        os.makedirs(os.path.dirname(caminho) or ".", exist_ok=True)

        self.conn = sqlite3.connect(caminho)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS notificados (
                link TEXT PRIMARY KEY,
                concurso TEXT,
                notificado_em DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        self.conn.commit()

    def ja_notificado(self, link):
        resultado = self.conn.execute(
            "SELECT 1 FROM notificados WHERE link = ?", (link,)
        ).fetchone()
        return resultado is not None

    def salvar(self, link, concurso):
        self.conn.execute(
            "INSERT OR IGNORE INTO notificados (link, concurso) VALUES (?, ?)",
            (link, concurso),
        )
        self.conn.commit()

    def fechar(self):
        self.conn.close()


class PostgresRepository(Repository):
    def __init__(self, creds: PostgresCredentials):
        import psycopg2
        self.conn = psycopg2.connect(
            host=creds.host,
            database=creds.database,
            user=creds.user,
            password=creds.password,
            port=creds.port,
        )
        cur = self.conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS notificados (
                link TEXT PRIMARY KEY,
                concurso TEXT,
                notificado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        self.conn.commit()
        cur.close()

    def ja_notificado(self, link):
        cur = self.conn.cursor()
        cur.execute("SELECT 1 FROM notificados WHERE link = %s", (link,))
        resultado = cur.fetchone()
        cur.close()
        return resultado is not None

    def salvar(self, link, concurso):
        cur = self.conn.cursor()
        cur.execute(
            "INSERT INTO notificados (link, concurso) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (link, concurso),
        )
        self.conn.commit()
        cur.close()

    def fechar(self):
        self.conn.close()


class DynamoRepository(Repository):
    """A tabela deve existir, com 'link' (String) como chave de partição."""

    def __init__(self, cfg: DynamoConfig):
        import boto3
        self.tabela = boto3.resource("dynamodb", region_name=cfg.regiao).Table(cfg.tabela)

    def ja_notificado(self, link):
        resposta = self.tabela.get_item(Key={"link": link})
        return "Item" in resposta

    def salvar(self, link, concurso):
        self.tabela.put_item(Item={
            "link": link,
            "concurso": concurso,
            "notificado_em": datetime.now(timezone.utc).isoformat(),
        })

    def fechar(self):
        pass


def criar_repositorio(cfg: BancoConfig) -> Repository:
    if cfg.tipo == "sqlite":
        return SQLiteRepository(cfg.caminho)
    if cfg.tipo == "postgres":
        return PostgresRepository(cfg.postgres)
    if cfg.tipo == "dynamo":
        return DynamoRepository(cfg.dynamo)
    raise ValueError(f"banco.tipo '{cfg.tipo}' não suportado")


def filtrar_novos(concursos: list[dict], repositorio: Repository) -> list[dict]:
    return [c for c in concursos if not repositorio.ja_notificado(c["Link"])]


def salvar_notificados(concursos: list[dict], repositorio: Repository) -> None:
    for concurso in concursos:
        repositorio.salvar(concurso["Link"], concurso["Concurso"])