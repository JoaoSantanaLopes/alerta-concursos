"""Cadastro pelo Telegram: cada mensagem recebida responde uma pergunta e gera a próxima."""
import hashlib
import hmac
import json
import os
import re
from html import escape
from localidades import UFS, alcances, normalizar, procurar_cidade, procurar_estado
from notificar import _telegram


PERGUNTAS = {
    "area": "👋 São só 3 perguntas.\n\n<b>1. Qual é a sua área?</b>\n"
            "Toque em uma opção. Se nenhuma servir, escreva o começo das palavras do cargo, separadas por vírgula: "
            "<i>matemat, estatist</i> pega matemática, estatística e estatístico.",
    "lugares": "<b>2. Onde você quer trabalhar?</b>\nEscreva o nome de uma cidade, como <i>Betim</i>.",
    "mais": "<b>Quer mais algum lugar?</b>\nEscreva outra cidade, de qualquer estado. "
            "Se não quiser, toque em Pronto.",
    "alcance": "Até onde você iria?",
    "incluir_nacional": "<b>3. Quer também os concursos nacionais?</b>\n"
                        "São os que valem para o país todo, como o da Receita Federal.",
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
        # As respostas ficam à parte até a última, e as preferências antigas valem até lá.
        pessoa.update(pausado=False, cadastro={"passo": "area", "lugares": {}})
        resposta, opcoes = perguntar(pessoa["cadastro"], areas)
    elif comando in ("/pausar", "/voltar"):
        pessoa["pausado"] = comando == "/pausar"
        resposta = "Avisos pausados. Use /voltar quando quiser." if pessoa["pausado"] else "Avisos ligados de novo."
    elif "cadastro" in pessoa:
        cadastro = pessoa["cadastro"]
        try:
            responder(cadastro, texto, areas)
            resposta, opcoes = perguntar(cadastro, areas)
        except ValueError as e:
            # Junto com o que corrigir podem vir sugestões. Sem elas, repete os botões da pergunta.
            resposta, *sugestoes = e.args
            opcoes = sugestoes[0] if sugestoes else perguntar(cadastro, areas)[1]
        except OSError as e:
            print(f"IBGE não respondeu: {type(e).__name__}")
            resposta = "Não consegui consultar a lista de cidades. Mande de novo daqui a pouco."
        if "passo" not in cadastro:
            pessoa = cadastro
    else:
        resposta = AJUDA
    repo.gravar("pessoas", pessoas={**pessoas, id_: pessoa})
    _telegram(resposta, id_, opcoes)


def perguntar(cadastro: dict, areas: dict) -> tuple[str, list | None]:
    """A pergunta do passo atual e os botões dela. Sem passo, o cadastro terminou."""
    passo = cadastro.get("passo")
    lugares = "\n".join(f"📍 {uf}: {resumir(cidades)}" for uf, cidades in cadastro["lugares"].items())
    if passo is None:
        area = cadastro["area"]
        area = area if isinstance(area, str) else ", ".join(area["radicais"] + area["siglas"])
        return (f"✅ <b>Pronto!</b>\n\n💼 {escape(area)}\n{lugares}\n"
                f"🇧🇷 Nacionais: {'sim' if cadastro['incluir_nacional'] else 'não'}\n\n{AJUDA}"), None
    if passo == "lugares" and lugares:
        return f"{lugares}\n\n{PERGUNTAS['mais']}", ["Pronto"]
    if passo == "alcance":
        return f"📍 <b>{cadastro['cidade']}</b>\n{PERGUNTAS['alcance']}", list(alcances(cadastro["cidade"]))
    return PERGUNTAS[passo], {"area": list(areas), "incluir_nacional": ["Sim", "Não"]}.get(passo)


def resumir(cidades: list[str]) -> str:
    if len(cidades) > 3:
        return f"{cidades[0]} e mais {len(cidades) - 1} cidades"
    return ", ".join(cidades) or "estado inteiro"


def responder(cadastro: dict, texto: str, areas: dict) -> None:
    """Guarda a resposta e vai para o próximo passo. ValueError explica o que corrigir."""
    passo, resposta = cadastro["passo"], normalizar(texto)
    if not resposta:
        raise ValueError("Não entendi. Responda com um texto.")

    if passo == "area":
        prontas = {normalizar(nome): nome for nome in areas}
        itens = [item.strip() for item in re.split(r"[,;\n]", texto) if normalizar(item)]
        # Palavra curta, como "RH", só vale inteira: como começo de palavra, casaria com tudo.
        cadastro["area"] = prontas.get(resposta) or {
            "radicais": [i for i in itens if len(i) > 3], "siglas": [i for i in itens if len(i) <= 3]}
        cadastro["passo"] = "lugares"

    elif passo == "lugares":
        if cadastro["lugares"] and resposta in ("pronto", "nao"):
            cadastro["passo"] = "incluir_nacional"
        elif botao := re.fullmatch(rf"Estado inteiro \(({UFS})\)", texto):
            adicionar(cadastro["lugares"], botao[1], [])
        elif uf := procurar_estado(texto):
            # Quem escreve "SP" pode querer só a capital: o estado todo entra só pelo botão.
            raise ValueError(f"Escreva uma cidade de {uf}, ou toque no botão se quiser o estado todo.",
                             [f"Estado inteiro ({uf})"])
        else:
            cidades, exato = procurar_cidade(texto)
            if not exato:
                dica = "Você quis dizer uma destas?" if cidades else "Confira o nome da cidade."
                raise ValueError(f"Não achei {escape(texto)}. {dica} Para um estado inteiro, escreva a sigla, "
                                 "como <i>SP</i>.", *([cidades] if cidades else []))
            if len(cidades) > 1:
                raise ValueError("Tem mais de uma com esse nome. Qual delas?", cidades)
            cadastro.update(passo="alcance", cidade=cidades[0])

    elif passo == "alcance":
        opcoes = alcances(cadastro["cidade"])
        if texto not in opcoes:
            raise ValueError("Toque em uma das opções.")
        cadastro["passo"] = "lugares"
        adicionar(cadastro["lugares"], cadastro.pop("cidade")[-2:], opcoes[texto])

    else:
        if resposta not in ("sim", "nao"):
            raise ValueError("Responda Sim ou Não.")
        cadastro["incluir_nacional"] = resposta == "sim"
        del cadastro["passo"]


def adicionar(lugares: dict, uf: str, cidades: list[str]) -> None:
    """Soma ao que a pessoa já escolheu. Lista vazia é o estado inteiro, que já inclui qualquer cidade."""
    # Cada estado são dezenas de páginas, e o tempo de busca é dividido entre todos.
    if uf not in lugares and len(lugares) == 5:
        raise ValueError("São até 5 estados. Toque em Pronto para seguir, ou use /preferencias para recomeçar.")
    antigas = lugares.get(uf, cidades)
    lugares[uf] = list(dict.fromkeys(antigas + cidades)) if antigas and cidades else []
