"""Lê o config.yaml e o .env, e acusa erro de configuração antes de começar a busca."""
import os
from pathlib import Path
import yaml
from dotenv import load_dotenv
from localidades import encontrar


CREDENCIAIS = {
    "telegram": ["BOT_TOKEN", "CHAT_ID"],
    "email": ["SMTP_USER", "SMTP_PASSWORD", "EMAIL_TO"],
}


def carregar_config(siglas: list[str], caminho: str = "config.yaml") -> dict:
    """Devolve a configuração com a lista de 'pessoas' e o que cada uma quer receber."""
    load_dotenv()
    cfg = yaml.safe_load(Path(caminho).read_text(encoding="utf-8"))

    canal = cfg["notificacao"]["canal"]
    if canal not in CREDENCIAIS:
        raise ValueError(f"notificacao.canal deve ser um destes: {', '.join(CREDENCIAIS)}")
    if faltando := [nome for nome in CREDENCIAIS[canal] if not os.getenv(nome)]:
        raise ValueError(f"Faltam no .env: {', '.join(faltando)}")

    pessoa = {**cfg["regiao"], "area": cfg["area"]}
    pessoa["ufs"] = siglas if pessoa["ufs"] == "todos" else pessoa["ufs"]
    pessoa["cidades"] = [] if pessoa["cidades"] == "todas" else pessoa["cidades"]
    if erradas := [uf for uf in pessoa["ufs"] if uf not in siglas]:
        raise ValueError(f"Estado desconhecido em regiao.ufs: {', '.join(erradas)}")

    cfg["pessoas"] = [pessoa]
    return cfg


def conferir_cidades(pessoas: list[dict], municipios: dict) -> None:
    for pessoa in pessoas:
        erradas = [c for c in pessoa["cidades"]
                   if not any(encontrar(f"de {c.title()}", municipios[uf]) for uf in pessoa["ufs"])]
        if erradas:
            raise ValueError(f"Cidade não encontrada nos estados escolhidos: {', '.join(erradas)}")
