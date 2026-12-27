"""Cadastro pelo Telegram: cada mensagem recebida responde uma pergunta e gera a próxima."""
import hashlib
import hmac
import json
import os
import re
from html import escape
from localidades import UFS, carregar_municipios, encontrar, normalizar
from notificar import _telegram


PERGUNTAS = {
    "area": "Qual área te interessa? Toque em uma opção ou escreva o começo das palavras do cargo, "
            "separadas por vírgula. Exemplo: <i>enferm, obstetr</i> pega enfermeiro, enfermagem e obstetra.",
    "ufs": "Em quais estados você aceitaria trabalhar? Escreva até 5 siglas, como <i>MG, SP</i>.",
    "cidades": "Quais cidades? Escreva separadas por vírgula, ou <i>todas</i>. "
               "Estado sem nenhuma cidade na sua lista vale inteiro.",
    "incluir_nacional": "Quer receber também os concursos nacionais?",
}
AJUDA = ("Os avisos chegam aos domingos.\n\n/preferencias para mudar o que você recebe\n/pausar para dar um tempo\n"
         "/voltar para receber de novo\n/sair para apagar seu cadastro")


def segredo() -> str:
    """O Telegram manda este valor em cada chamada, e só ele e o programa sabem calculá-lo."""
    return hashlib.sha256(os.environ["BOT_TOKEN"].encode()).hexdigest()


def receber(event: dict, areas: dict, repo) -> dict:
    """Chamada HTTP feita pelo Telegram."""
    if not hmac.compare_digest(event["headers"].get("x-telegram-bot-api-secret-token", ""), segredo()):
        return {"statusCode": 403}
    try:
        atender(json.loads(event["body"]), areas, repo)
    except Exception as e:
        # Responde 200 mesmo assim: com erro, o Telegram repetiria a mesma mensagem sem parar.
        print(f"Erro no bot: {e!r}")
    return {"statusCode": 200}


def atender(update: dict, areas: dict, repo) -> None:
    evento = update.get("message") or update.get("my_chat_member")
    if not evento or evento["chat"]["type"] != "private":
        return
    id_ = str(evento["chat"]["id"])
    pessoas = repo.ler("pessoas").get("pessoas", {})
    pessoa = pessoas.get(id_)

    if "my_chat_member" in update:
        # Quem bloqueia o bot para de contar, para o programa não buscar à toa.
        if pessoa and evento["new_chat_member"]["status"] == "kicked":
            repo.gravar("pessoas", pessoas={**pessoas, id_: {**pessoa, "pausado": True}})
        return

    texto = evento.get("text", "").strip()
    comando, _, convite = texto.partition(" ")
    if pessoa is None:
        if comando != "/start" or not hmac.compare_digest(convite.encode(), os.environ["CONVITE"].encode()):
            _telegram("Para entrar, abra o link de convite que você recebeu.", id_)
            return
        pessoa = {}

    opcoes = None
    if comando == "/sair":
        del pessoas[id_]
        repo.gravar("pessoas", pessoas=pessoas)
        _telegram("Seu cadastro foi apagado. Para voltar, abra o link de convite de novo.", id_)
        return
    if comando in ("/start", "/preferencias"):
        pessoa = {**pessoa, "passo": "area", "pausado": False}
        resposta, opcoes = PERGUNTAS["area"], list(areas)
    elif comando in ("/pausar", "/voltar"):
        pessoa["pausado"] = comando == "/pausar"
        resposta = "Avisos pausados. Use /voltar quando quiser." if pessoa["pausado"] else "Avisos ligados de novo."
    elif "passo" in pessoa:
        try:
            resposta, opcoes = avancar(pessoa, texto, areas)
        except ValueError as e:
            resposta = escape(str(e))
    else:
        resposta = AJUDA
    repo.gravar("pessoas", pessoas={**pessoas, id_: pessoa})
    _telegram(resposta, id_, opcoes)


def avancar(pessoa: dict, texto: str, areas: dict) -> tuple[str, list | None]:
    """Guarda a resposta e devolve a próxima pergunta. ValueError explica o que corrigir."""
    passo = pessoa["passo"]
    pessoa[passo] = interpretar(passo, texto, pessoa, areas)
    if passo == "ufs":
        pessoa["cidades"] = []  # as antigas podem ser de outro estado
    passos = list(PERGUNTAS)
    if passo != passos[-1]:
        pessoa["passo"] = passos[passos.index(passo) + 1]
        return PERGUNTAS[pessoa["passo"]], ["Sim", "Não"] if pessoa["passo"] == passos[-1] else None

    del pessoa["passo"]
    area = pessoa["area"] if isinstance(pessoa["area"], str) else ", ".join(sum(pessoa["area"].values(), []))
    return (f"Pronto! Você recebe no próximo domingo.\n\n<b>Área:</b> {escape(area)}\n"
            f"<b>Estados:</b> {', '.join(pessoa['ufs'])}\n"
            f"<b>Cidades:</b> {escape(', '.join(pessoa['cidades'])) or 'todas'}\n"
            f"<b>Nacionais:</b> {'sim' if pessoa['incluir_nacional'] else 'não'}\n\n{AJUDA}"), None


def interpretar(passo: str, texto: str, pessoa: dict, areas: dict):
    itens = [item.strip() for item in re.split(r"[,;\n]", texto) if normalizar(item)]
    if not itens:
        raise ValueError("Não entendi. Responda com um texto.")

    if passo == "area":
        prontas = {normalizar(nome): nome for nome in areas}
        # Palavra curta, como "RH", só vale inteira: como começo de palavra, casaria com tudo.
        return prontas.get(normalizar(texto)) or {
            "radicais": [i for i in itens if len(i) > 3], "siglas": [i for i in itens if len(i) <= 3]}

    if passo == "ufs":
        validas = UFS.split("|")
        siglas = [s for s in re.split(r"[\s,;]+", texto.upper()) if s and s != "E"]
        if erradas := [s for s in siglas if s not in validas]:
            raise ValueError(f"Não conheço: {', '.join(erradas)}. Use só as siglas, como MG, SP.")
        # Cada estado são dezenas de páginas, e o tempo de busca é dividido entre todos.
        if len(set(siglas)) > 5:
            raise ValueError("São até 5 estados. Mande só os principais.")
        return list(dict.fromkeys(siglas))

    if passo == "cidades":
        if normalizar(texto).startswith("todas"):
            return []
        municipios = [carregar_municipios(uf) for uf in pessoa["ufs"]]
        if erradas := [c for c in itens if not any(encontrar(f"de {c.title()}", m) for m in municipios)]:
            raise ValueError(f"Não achei nos seus estados: {', '.join(erradas)}. Confira e mande a lista inteira.")
        return itens

    if normalizar(texto) not in ("sim", "nao"):
        raise ValueError("Responda Sim ou Não.")
    return normalizar(texto) == "sim"
