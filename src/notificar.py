"""
Módulo de notificação.
Recebe credenciais e preferências via Config.
"""
import html
import smtplib
from abc import ABC, abstractmethod
from email.mime.text import MIMEText
import pandas as pd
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
    (INDETERMINADO, "🔎 {n} concurso(s) para revisar — região não confirmada"),
]


# === FORMATAÇÃO ===

def _esc(valor) -> str:
    return html.escape(str(valor))


def _tem(row, coluna) -> bool:
    return coluna in row and pd.notna(row[coluna]) and str(row[coluna]).strip() != ""


def _analise(row) -> str:
    texto = str(row["Análise IA"])
    if len(texto) > LIMITE_ANALISE:
        texto = texto[:LIMITE_ANALISE] + "\n... (análise truncada)"
    return texto


def _grupos(df: pd.DataFrame):
    """Separa o DataFrame nos grupos de notificação, na ordem de GRUPOS."""
    regioes = df["Região"] if "Região" in df else pd.Series(NA_REGIAO, index=df.index)
    for regiao, cabecalho in GRUPOS:
        grupo = df[regioes == regiao]
        if not grupo.empty:
            yield cabecalho.format(n=len(grupo)), grupo


def _formatar(row) -> str:
    linhas = [
        f"📌 <b>{_esc(row['Concurso'])}</b>",
        f"💰 {_esc(row.get('Salário Até', '-'))} | 🎓 {_esc(row.get('Nível', '-'))} | 👥 {_esc(row.get('Vagas', '-'))} vaga(s)",
        f"📅 Inscrição até: {_esc(row.get('Inscrição Até', '-'))}",
    ]
    if _tem(row, "Cargos Encontrados"):
        linhas.append(f"💼 {_esc(row['Cargos Encontrados'])}")
    if row.get("Origem") == "NACIONAL":
        linhas.append("🇧🇷 Abrangência nacional")
    linhas.append(f"🔗 <a href=\"{_esc(row['Link'])}\">Ver edital</a>")
    if _tem(row, "Análise IA"):
        linhas.append(f"\n🤖 Análise:\n{_esc(_analise(row))}")

    msg = "\n".join(linhas)
    if len(msg) > LIMITE_TELEGRAM:
        return f"📌 <b>{_esc(row['Concurso'])}</b>\n🔗 <a href=\"{_esc(row['Link'])}\">Ver edital</a>"
    return msg


def _formatar_email(row) -> str:
    texto = f"- {row['Concurso']} | {row.get('Salário Até', '-')} | Até {row.get('Inscrição Até', '-')}\n"
    if _tem(row, "Cargos Encontrados"):
        texto += f"  {row['Cargos Encontrados']}\n"
    texto += f"  {row['Link']}\n"
    if _tem(row, "Análise IA"):
        texto += f"\n  Análise:\n{_analise(row)}\n"
    return texto + "\n"


# === CLASSES ===

class Notifier(ABC):
    @abstractmethod
    def enviar(self, df: pd.DataFrame) -> pd.DataFrame:
        """Retorna o DataFrame dos itens efetivamente enviados."""
        pass


class TelegramNotifier(Notifier):
    def __init__(self, creds: TelegramCredentials):
        self.chat_id = creds.chat_id
        self.url = f"https://api.telegram.org/bot{creds.bot_token}/sendMessage"

    def enviar(self, df):
        if df.empty:
            return df

        enviados = []
        for cabecalho, grupo in _grupos(df):
            try:
                self._postar(f"<b>{html.escape(cabecalho)}</b>")
            except Exception as e:
                print(f"⚠️ Falha no cabeçalho Telegram: {e}")

            for idx, row in grupo.iterrows():
                try:
                    self._postar(_formatar(row))
                    enviados.append(idx)
                except Exception as e:
                    print(f"⚠️ Falha ao enviar '{row['Concurso']}': {e}")

        return df.loc[enviados]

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

    def enviar(self, df):
        if df.empty:
            return df

        corpo = ""
        for cabecalho, grupo in _grupos(df):
            corpo += f"{cabecalho}\n\n"
            for _, row in grupo.iterrows():
                corpo += _formatar_email(row)

        msg = MIMEText(corpo)
        msg["Subject"] = f"🔔 {len(df)} concurso(s) novo(s)"
        msg["From"] = self.user
        msg["To"] = self.destinatario

        try:
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.starttls()
                server.login(self.user, self.password)
                server.send_message(msg)
            return df
        except Exception as e:
            print(f"⚠️ Falha ao enviar email: {e}")
            return df.iloc[0:0]


def criar_notificador(cfg: NotificacaoConfig) -> Notifier:
    if cfg.canal == "telegram":
        return TelegramNotifier(cfg.telegram)
    if cfg.canal == "email":
        return EmailNotifier(cfg.email_server, cfg.email)
    raise ValueError(f"Canal '{cfg.canal}' não suportado")
