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


def enviar(concursos: list[dict], destino: str, cfg: dict) -> list[dict]:
    """Junta os concursos no menor número de mensagens. Retorna os efetivamente enviados."""
    partes = []
    for regiao, titulo in GRUPOS.items():
        grupo = [c for c in concursos if c["Região"] == regiao]
        if grupo:
            partes += [(f"<b>{titulo.format(len(grupo))}</b>", None)] + [(_formatar(c), c) for c in grupo]

    mensagens = [[]]
    for parte in partes:
        # O Telegram aceita até 4096 caracteres por mensagem.
        if sum(len(texto) + 2 for texto, _ in [*mensagens[-1], parte]) > 4096:
            mensagens.append([])
        mensagens[-1].append(parte)

    enviados = []
    for mensagem in mensagens:
        texto = "\n\n".join(texto for texto, _ in mensagem)
        if texto and _entregar(texto, "🔔 Concursos novos", destino, cfg):
            enviados += [c for _, c in mensagem if c]
    return enviados


def avisar(texto: str, destino: str, cfg: dict) -> None:
    """Avisa quem cuida do programa que algo quebrou."""
    _entregar(escape(texto[:3000]), "⚠️ Problema na busca de concursos", destino, cfg)


def _entregar(texto: str, assunto: str, destino: str, cfg: dict) -> bool:
    if cfg["canal"] == "email":
        return _email(texto, assunto, destino, cfg["email"])
    return _telegram(texto, destino)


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


def _telegram(texto: str, destino: str, opcoes: list[str] | None = None) -> bool:
    """As 'opcoes' viram botões, que respondem com o próprio texto."""
    url = f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage"
    mensagem = {
        "chat_id": destino,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if opcoes:
        colunas = 2 if len(opcoes) > 5 else 1
        linhas = [opcoes[i:i + colunas] for i in range(0, len(opcoes), colunas)]
        mensagem["reply_markup"] = {"keyboard": linhas, "one_time_keyboard": True,
                                    "resize_keyboard": True}
    try:
        resposta = requests.post(url, json=mensagem, timeout=30)
    except requests.RequestException as e:
        # Só o tipo do erro: a mensagem dele traz a URL, que contém o token.
        print(f"Falha no Telegram: {type(e).__name__}")
        return False
    if not resposta.ok:
        print(f"Falha no Telegram: {resposta.text}")
    return resposta.ok


def _email(texto: str, assunto: str, destino: str, cfg: dict) -> bool:
    msg = MIMEText(texto.replace("\n", "<br>"), "html")
    msg["Subject"] = assunto
    msg["From"] = os.environ["SMTP_USER"]
    msg["To"] = destino
    try:
        with smtplib.SMTP(cfg["smtp_host"], cfg["smtp_port"]) as servidor:
            servidor.starttls()
            servidor.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            servidor.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        print(f"Falha no e-mail: {type(e).__name__}")
        return False
    return True
