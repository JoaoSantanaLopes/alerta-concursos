"""
Módulo de notificação.
Recebe credenciais e preferências via Config.
"""
import html
import smtplib
from abc import ABC, abstractmethod
from email.mime.text import MIMEText
import requests
from config import (
    EmailCredentials,
    EmailServerConfig,
    NotificacaoConfig,
    TelegramCredentials,
)
from scraper_pci import NA_REGIAO, INDETERMINADO


LIMITE_TELEGRAM = 4096
LIMITE_ANALISE = 2500

GRUPOS = [
    (NA_REGIAO, "🔔 {n} concurso(s) novo(s) na sua região!"),
    (INDETERMINADO, "🔎 {n} concurso(s) para revisar (região não confirmada)"),
]


# === FORMATAÇÃO ===

def _esc(valor) -> str:
    return html.escape(str(valor))


def _tem(concurso: dict, chave: str) -> bool:
    valor = concurso.get(chave)
    return valor is not None and str(valor).strip() != ""


def _analise(concurso: dict) -> str:
    texto = str(concurso["Análise IA"])
    if len(texto) > LIMITE_ANALISE:
        texto = texto[:LIMITE_ANALISE] + "\n... (análise truncada)"
    return texto


def _grupos(concursos: list[dict]):
    """Separa os concursos nos grupos de notificação, na ordem de GRUPOS."""
    for regiao, cabecalho in GRUPOS:
        grupo = [c for c in concursos if c.get("Região", NA_REGIAO) == regiao]
        if grupo:
            yield cabecalho.format(n=len(grupo)), grupo


def _formatar(concurso: dict) -> str:
    linhas = [
        f"📌 <b>{_esc(concurso['Concurso'])}</b>",
        f"💰 {_esc(concurso.get('Salário Até', '-'))} | 🎓 {_esc(concurso.get('Nível', '-'))} | 👥 {_esc(concurso.get('Vagas', '-'))} vaga(s)",
        f"📅 Inscrição até: {_esc(concurso.get('Inscrição Até', '-'))}",
    ]
    if _tem(concurso, "Cargos Encontrados"):
        linhas.append(f"💼 {_esc(concurso['Cargos Encontrados'])}")
    if concurso.get("Origem") == "NACIONAL":
        linhas.append("🇧🇷 Abrangência nacional")
    linhas.append(f"🔗 <a href=\"{_esc(concurso['Link'])}\">Ver edital</a>")
    if _tem(concurso, "Análise IA"):
        linhas.append(f"\n🤖 Análise:\n{_esc(_analise(concurso))}")

    msg = "\n".join(linhas)
    if len(msg) > LIMITE_TELEGRAM:
        return f"📌 <b>{_esc(concurso['Concurso'])}</b>\n🔗 <a href=\"{_esc(concurso['Link'])}\">Ver edital</a>"
    return msg


def _formatar_email(concurso: dict) -> str:
    texto = f"- {concurso['Concurso']} | {concurso.get('Salário Até', '-')} | Até {concurso.get('Inscrição Até', '-')}\n"
    if _tem(concurso, "Cargos Encontrados"):
        texto += f"  {concurso['Cargos Encontrados']}\n"
    texto += f"  {concurso['Link']}\n"
    if _tem(concurso, "Análise IA"):
        texto += f"\n  Análise:\n{_analise(concurso)}\n"
    return texto + "\n"


# === CLASSES ===

class Notifier(ABC):
    @abstractmethod
    def enviar(self, concursos: list[dict]) -> list[dict]:
        """Retorna os concursos efetivamente enviados."""
        pass


class TelegramNotifier(Notifier):
    def __init__(self, creds: TelegramCredentials):
        self.chat_id = creds.chat_id
        self.url = f"https://api.telegram.org/bot{creds.bot_token}/sendMessage"

    def enviar(self, concursos):
        enviados = []
        for cabecalho, grupo in _grupos(concursos):
            try:
                self._postar(f"<b>{html.escape(cabecalho)}</b>")
            except Exception as e:
                print(f"⚠️ Falha no cabeçalho Telegram: {e}")

            for concurso in grupo:
                try:
                    self._postar(_formatar(concurso))
                    enviados.append(concurso)
                except Exception as e:
                    print(f"⚠️ Falha ao enviar '{concurso['Concurso']}': {e}")

        return enviados

    def _postar(self, texto):
        payload = {
            "chat_id": self.chat_id,
            "text": texto,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        resp = requests.post(self.url, json=payload, timeout=30)
        if not resp.ok:
            raise RuntimeError(f"Erro Telegram: {resp.status_code} - {resp.text}")


class EmailNotifier(Notifier):
    def __init__(self, server: EmailServerConfig, creds: EmailCredentials):
        self.smtp_host = server.smtp_host
        self.smtp_port = server.smtp_port
        self.user = creds.user
        self.password = creds.password
        self.destinatario = creds.destinatario

    def enviar(self, concursos):
        corpo = ""
        for cabecalho, grupo in _grupos(concursos):
            corpo += f"{cabecalho}\n\n"
            for concurso in grupo:
                corpo += _formatar_email(concurso)

        msg = MIMEText(corpo)
        msg["Subject"] = f"🔔 {len(concursos)} concurso(s) novo(s)"
        msg["From"] = self.user
        msg["To"] = self.destinatario

        try:
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.starttls()
                server.login(self.user, self.password)
                server.send_message(msg)
            return concursos
        except Exception as e:
            print(f"⚠️ Falha ao enviar email: {e}")
            return []


def criar_notificador(cfg: NotificacaoConfig) -> Notifier:
    if cfg.canal == "telegram":
        return TelegramNotifier(cfg.telegram)
    if cfg.canal == "email":
        return EmailNotifier(cfg.email_server, cfg.email)
    raise ValueError(f"Canal '{cfg.canal}' não suportado")
