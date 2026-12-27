"""Lê o config.yaml e o .env, e acusa erro de configuração antes de começar a busca."""
import os
from pathlib import Path
import yaml
from dotenv import load_dotenv
from localidades import encontrar


# A última é o endereço do dono, que recebe os avisos de problema.
CREDENCIAIS = {
    "telegram": ["BOT_TOKEN", "CHAT_ID"],
    "email": ["SMTP_USER", "SMTP_PASSWORD", "EMAIL_TO"],
}


def carregar_config(caminho: str = "config.yaml") -> dict:
    load_dotenv()
    cfg = yaml.safe_load(Path(caminho).read_text(encoding="utf-8"))

    canal = cfg["notificacao"]["canal"]
    if canal not in CREDENCIAIS:
        raise ValueError(f"notificacao.canal deve ser um destes: {', '.join(CREDENCIAIS)}")
    if faltando := [nome for nome in CREDENCIAIS[canal] if not os.getenv(nome)]:
        raise ValueError(f"Faltam no .env: {', '.join(faltando)}")

    cfg["dono"] = os.environ[CREDENCIAIS[canal][-1]]
    return cfg


def conferir_cidades(pessoas: dict, municipios: dict) -> None:
    for pessoa in pessoas.values():
        erradas = [c for c in pessoa["cidades"]
                   if not any(encontrar(f"de {c.title()}", municipios[uf]) for uf in pessoa["ufs"])]
        if erradas:
            raise ValueError(f"Cidade não encontrada nos estados escolhidos: {', '.join(erradas)}")
