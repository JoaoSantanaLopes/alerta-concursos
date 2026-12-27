import time
import bot
import scraper_ache
import scraper_pci
from config import carregar_config
from filtros import FORA, ainda_aberto, avaliar, chave, paga_pouco, resolver_regiao
from localidades import carregar_estados, carregar_municipios
from notificar import avisar, enviar
from repository import Dynamo, SQLite, assinar, compactar, descompactar


# Segundos de busca. O Lambda é encerrado em 300 e precisa de folga para enviar o que achou.
TEMPO_DE_BUSCA = 200


def ler_novos(fonte, estados: list[dict], pessoas: dict, municipios: dict, repo, fim: float,
              erros: list[str]) -> list[dict]:
    """Junta as notícias já guardadas às novas, que são as únicas abertas. Anota os 'erros'."""
    listados, falhas = [], 0
    for secao in fonte.secoes(estados, any(p["incluir_nacional"] for p in pessoas.values())):
        try:
            listados += fonte.listar(*secao)
        except Exception as e:
            erros.append(f"{fonte.NOME}, página {secao[0]}: {e}")
            falhas += 1
            if falhas == 2:  # fora do ar: não gasta o tempo da outra fonte
                break
    if not listados and not falhas:
        erros.append(f"{fonte.NOME}: listagem vazia, o site provavelmente mudou")

    lidos, candidatos = [], []
    for c in filter(ainda_aberto, listados):
        interessados = [id_ for id_, p in pessoas.items()
                        if resolver_regiao(c, c["Concurso"], p, municipios) != FORA and not paga_pouco(c, p)]
        registro = repo.ler(c["Link"]) if interessados else {}
        recebido = registro.get("enviado_para", {})
        item = {"Assinatura": assinar(c), "Recebido": recebido, "Concurso": c,
                "Pendentes": [id_ for id_ in interessados if id_ not in recebido]}
        if registro.get("assinatura") == item["Assinatura"]:
            lidos.append({**item, "Pagina": descompactar(registro["pagina"]), "Gravar": False})
        elif item["Pendentes"]:
            candidatos.append(item)
    print(f"{fonte.NOME}: abrindo {len(candidatos)} de {len(listados)} notícia(s), {len(lidos)} já guardada(s)...")

    novas, completas = [], 0
    for i, item in enumerate(candidatos):
        if time.monotonic() > fim:
            erros.append(f"{fonte.NOME}: faltou tempo, {len(candidatos) - i} notícia(s) ficaram para a próxima")
            candidatos = candidatos[:i]
            break
        time.sleep(0.3)
        c = item["Concurso"]
        try:
            pagina = fonte.detalhar(c)
        except Exception as e:
            print(f"  Erro ao abrir {c['Link']}: {e}")
            continue
        if not pagina["Cargos"]:
            continue
        completas += pagina["Inscrição Até"] != "-"
        # Guarda só o que a página acrescenta à listagem.
        novas.append({**item, "Gravar": True, "Pagina": {k: v for k, v in pagina.items() if c.get(k) != v}})

    if len(candidatos) >= 5 and completas < len(candidatos) / 2:
        erros.append(f"{fonte.NOME}: só {completas} de {len(candidatos)} notícias lidas com cargos e prazo, "
                     "o site mudou ou está bloqueando")
    return lidos + novas


def tirar_repetidos(avisos: list[dict], id_: str, municipios: dict, repo) -> list[dict]:
    """Só compara entre fontes: na mesma fonte, dois links são dois concursos."""
    unicos, fontes = [], {}
    for aviso in avisos:
        orgao = aviso["Chave"] = chave(aviso, municipios)
        fonte = orgao and (fontes.get(orgao) or repo.ler(orgao).get("enviado_para", {}).get(id_))
        if not fonte or fonte == aviso["Fonte"]:
            fontes[orgao] = aviso["Fonte"]
            unicos.append(aviso)
    return unicos


def main(event=None, context=None):
    cfg = carregar_config()
    banco = cfg["banco"]
    repo = Dynamo(**banco["dynamo"]) if banco["tipo"] == "dynamo" else SQLite(banco["caminho"])
    if "requestContext" in (event or {}):  # veio do Telegram, e não do agendamento
        return bot.receber(event, cfg["areas"], repo)
    try:
        executar(cfg, repo)
    except Exception as e:
        avisar(f"⚠️ Problema na busca de concursos: {e}", cfg["dono"], cfg["notificacao"])
        raise


def executar(cfg: dict, repo) -> None:
    fim = time.monotonic() + TEMPO_DE_BUSCA
    # Fica de fora quem pausou ou ainda não respondeu a última pergunta do cadastro.
    pessoas = {id_: {**p, "area": cfg["areas"].get(str(p["area"]), p["area"])}
               for id_, p in repo.ler("pessoas").get("pessoas", {}).items()
               if "lugares" in p and not p.get("pausado")}
    if not pessoas:
        raise RuntimeError("ninguém cadastrado")

    # Soma o que todos pediram, para buscar cada estado uma vez só.
    estados = carregar_estados()
    ufs = sorted({uf for p in pessoas.values() for uf in p["lugares"]})
    municipios = {uf: carregar_municipios(uf) for uf in ufs}

    lidos, erros = [], []
    for fonte in (scraper_pci, scraper_ache):
        try:
            lidos += ler_novos(fonte, [estados[uf] for uf in ufs], pessoas, municipios, repo, fim, erros)
        except Exception as e:
            # Uma fonte fora do ar não impede o aviso da outra.
            erros.append(f"{fonte.NOME}: {e}")

    try:
        for numero, (id_, pessoa) in enumerate(pessoas.items(), 1):
            pendentes = [{**item["Concurso"], **item["Pagina"]} for item in lidos if id_ in item["Pendentes"]]
            avisos = [a for c in pendentes if ainda_aberto(c) and (a := avaliar(c, pessoa, municipios))]
            novos = tirar_repetidos(avisos, id_, municipios, repo)
            enviados = enviar(novos, id_, cfg["notificacao"])
            # O repetido conta como recebido. O que falhou é tentado de novo na próxima.
            entregues = {a["Link"] for a in avisos} - {c["Link"] for c in novos if c not in enviados}
            for item in lidos:
                if item["Concurso"]["Link"] in entregues:
                    item["Recebido"][id_] = item["Concurso"]["Fonte"]
                    item["Gravar"] = True
            for c in enviados:
                if c["Chave"]:
                    recebido = repo.ler(c["Chave"]).get("enviado_para", {})
                    repo.gravar(c["Chave"], concurso=c["Concurso"], enviado_para={**recebido, id_: c["Fonte"]})
            print(f"Pessoa {numero}: {len(enviados)} de {len(novos)} concurso(s) enviados.")
    finally:
        # Mesmo com erro no meio, para não reabrir as páginas nem repetir os avisos já enviados.
        for item in lidos:
            if item["Gravar"]:
                repo.gravar(item["Concurso"]["Link"], concurso=item["Concurso"]["Concurso"],
                            enviado_para=item["Recebido"], assinatura=item["Assinatura"],
                            pagina=compactar(item["Pagina"]))

    if erros:
        raise RuntimeError("; ".join(erros))


if __name__ == "__main__":
    main()
