import hashlib
import json
import time
from datetime import datetime, timezone
import scraper_ache
import scraper_pci
from config import carregar_config, conferir_cidades
from filtros import FORA, ainda_aberto, avaliar, chave, resolver_regiao
from localidades import carregar_estados, carregar_municipios
from notificar import avisar, enviar
from repository import Dynamo, SQLite, lido_ha_pouco


# Segundos de busca. O Lambda é encerrado em 240 e precisa de folga para enviar o que achou.
TEMPO_DE_BUSCA = 150


def ler_novos(fonte, estados: list[dict], pessoas: dict, municipios: dict, repo, fim: float,
              erros: list[str]) -> list[dict]:
    """Lê as notícias que podem interessar a quem ainda não as recebeu. Anota os 'erros'."""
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

    # O filtro muda quando alguém entra ou muda as preferências, e aí tudo é lido de novo.
    filtro = hashlib.md5(json.dumps(pessoas, sort_keys=True).encode()).hexdigest()
    leitura = {"lido_em": datetime.now(timezone.utc).isoformat(), "filtro": filtro}
    candidatos = []
    for c in filter(ainda_aberto, listados):
        interessados = [id_ for id_, p in pessoas.items()
                        if resolver_regiao(c, c["Concurso"], p, municipios) != FORA]
        registro = repo.ler(c["Link"]) if interessados else {}
        c["Recebido"] = registro.get("enviado_para", {})
        c["Pendentes"] = [id_ for id_ in interessados if id_ not in c["Recebido"]]
        if c["Pendentes"] and not lido_ha_pouco(registro, filtro):
            candidatos.append(c)
    print(f"{fonte.NOME}: abrindo {len(candidatos)} de {len(listados)} notícia(s)...")

    lidos, completos = [], 0
    for i, concurso in enumerate(candidatos):
        if time.monotonic() > fim:
            erros.append(f"{fonte.NOME}: faltou tempo, {len(candidatos) - i} notícia(s) ficaram para a próxima")
            candidatos = candidatos[:i]
            break
        time.sleep(0.3)
        try:
            concurso = fonte.detalhar(concurso)
        except Exception as e:
            print(f"  Erro ao abrir {concurso['Link']}: {e}")
            continue
        if not concurso["Cargos"]:
            continue
        completos += concurso["Inscrição Até"] != "-"
        avisos = {id_: avaliar(concurso, pessoas[id_], municipios)
                  for id_ in concurso["Pendentes"] if ainda_aberto(concurso)}
        lidos.append({**concurso, "Leitura": leitura, "Avisos": {id_: aviso for id_, aviso in avisos.items() if aviso}})

    if len(candidatos) >= 5 and completos < len(candidatos) / 2:
        erros.append(f"{fonte.NOME}: só {completos} de {len(candidatos)} notícias lidas com cargos e prazo, "
                     "o site mudou ou está bloqueando")
    return lidos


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
    try:
        executar(cfg)
    except Exception as e:
        avisar(f"⚠️ Problema na busca de concursos: {e}", cfg["dono"], cfg["notificacao"])
        raise


def executar(cfg: dict) -> None:
    fim = time.monotonic() + TEMPO_DE_BUSCA
    banco = cfg["banco"]
    repo = Dynamo(**banco["dynamo"]) if banco["tipo"] == "dynamo" else SQLite(banco["caminho"])
    pessoas = {id_: {**p, "area": cfg["areas"][p["area"]]}
               for id_, p in repo.ler("pessoas").get("pessoas", {}).items()}
    if not pessoas:
        raise RuntimeError("ninguém cadastrado no banco")

    # Soma o que todos pediram, para buscar cada estado uma vez só.
    estados = carregar_estados()
    ufs = sorted({uf for p in pessoas.values() for uf in p["ufs"]})
    municipios = {uf: carregar_municipios(uf) for uf in ufs}
    conferir_cidades(pessoas, municipios)

    lidos, erros = [], []
    for fonte in (scraper_pci, scraper_ache):
        try:
            lidos += ler_novos(fonte, [estados[uf] for uf in ufs], pessoas, municipios, repo, fim, erros)
        except Exception as e:
            # Uma fonte fora do ar não impede o aviso da outra.
            erros.append(f"{fonte.NOME}: {e}")

    falhas = set()
    for numero, id_ in enumerate(pessoas, 1):
        avisos = [c["Avisos"][id_] for c in lidos if id_ in c["Avisos"]]
        novos = tirar_repetidos(avisos, id_, municipios, repo)
        enviados = enviar(novos, id_, cfg["notificacao"])
        falhas |= {(id_, c["Link"]) for c in novos if c not in enviados}
        for c in enviados:
            if c["Chave"]:
                recebido = repo.ler(c["Chave"]).get("enviado_para", {})
                repo.gravar(c["Chave"], concurso=c["Concurso"], enviado_para={**recebido, id_: c["Fonte"]})
        print(f"Pessoa {numero}: {len(enviados)} de {len(novos)} concurso(s) enviados.")

    for c in lidos:
        entregues = {id_: c["Fonte"] for id_ in c["Avisos"] if (id_, c["Link"]) not in falhas}
        # Se faltou alguém, não conta como lido, para tentar de novo na próxima.
        leitura = c["Leitura"] if len(entregues) == len(c["Avisos"]) else {}
        repo.gravar(c["Link"], concurso=c["Concurso"], enviado_para={**c["Recebido"], **entregues}, **leitura)

    if erros:
        raise RuntimeError("; ".join(erros))


if __name__ == "__main__":
    main()
