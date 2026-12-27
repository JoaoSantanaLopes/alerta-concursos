"""Envio dos concursos por Telegram ou email. As credenciais vêm do .env."""
import os
import re
import smtplib
from email.mime.text import MIMEText
from html import escape
import requests
from filtros import INDETERMINADO, NA_REGIAO


GRUPOS = {
    NA_REGIAO: "🔔 {} concurso(s) novo(s) na sua região!",
    INDETERMINADO: "🔎 {} concurso(s) para revisar (região não confirmada)",
}

# O site publica cada mudança do edital como uma notícia nova.
ATUALIZACOES = {
    "prorrog": "Inscrições prorrogadas",
    "reabre|reabert": "Inscrições reabertas",
    "retific": "Edital retificado",
}


def enviar(concursos: list[dict], cfg: dict) -> list[dict]:
    """Retorna os concursos efetivamente enviados."""
    grupos = []
    for regiao, titulo in GRUPOS.items():
        grupo = [c for c in concursos if c["Região"] == regiao]
        if grupo:
            grupos.append((f"<b>{titulo.format(len(grupo))}</b>", grupo))

    if cfg["canal"] == "email":
        textos = [t for titulo, grupo in grupos for t in (titulo, *map(_formatar, grupo))]
        _email("\n\n".join(textos), f"🔔 {len(concursos)} concurso(s) novo(s)", cfg["email"])
        return concursos

    enviados = []
    for titulo, grupo in grupos:
        _telegram(titulo)
        enviados += [c for c in grupo if _telegram(_formatar(c))]
    return enviados


def avisar(texto: str, cfg: dict) -> None:
    """Avisa quem cuida do programa que algo quebrou."""
    texto = escape(texto[:3000])
    if cfg["canal"] == "email":
        _email(texto, "⚠️ Problema na busca de concursos", cfg["email"])
    else:
        _telegram(texto)


def _formatar(concurso: dict) -> str:
    c = {campo: escape(str(valor)[:3000]) for campo, valor in concurso.items()}
    noticia = f"{concurso['Link']} {concurso['Concurso']}".lower()
    atualizacao = [f"🔄 {texto}" for padrao, texto in ATUALIZACOES.items() if re.search(padrao, noticia)]
    return "\n".join([
        *atualizacao[:1],
        f"📌 <b>{c['Concurso']}</b>",
        f"💰 {c.get('Salário', '-')} | 🎓 {c.get('Nível', '-')} | 👥 {c.get('Vagas', '-')} vaga(s)",
        f"📅 Inscrição até: {c['Inscrição Até']}",
        f"💼 {c['Cargos Encontrados']}",
        *([] if concurso["UFs"] else ["🇧🇷 Abrangência nacional"]),
        f"🔗 <a href=\"{c['Link']}\">Ver no {c['Fonte']}</a>",
    ])


def _telegram(texto: str) -> bool:
    url = f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage"
    mensagem = {
        "chat_id": os.environ["CHAT_ID"],
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        resposta = requests.post(url, json=mensagem, timeout=30)
    except requests.RequestException as e:
        # Só o tipo do erro: a mensagem dele traz a URL, que contém o token.
        print(f"Falha no Telegram: {type(e).__name__}")
        return False
    if not resposta.ok:
        print(f"Falha no Telegram: {resposta.text}")
    return resposta.ok


def _email(texto: str, assunto: str, cfg: dict) -> None:
    msg = MIMEText(texto.replace("\n", "<br>"), "html")
    msg["Subject"] = assunto
    msg["From"] = os.environ["SMTP_USER"]
    msg["To"] = os.environ["EMAIL_TO"]
    with smtplib.SMTP(cfg["smtp_host"], cfg["smtp_port"]) as servidor:
        servidor.starttls()
        servidor.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        servidor.send_message(msg)
