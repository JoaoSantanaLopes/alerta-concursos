import hashlib
import time
from datetime import datetime, timezone
import scraper_ache
import scraper_pci
from config import carregar_config, conferir_cidades
from filtros import FORA, ainda_aberto, avaliar, chave, resolver_regiao
from localidades import UFS, carregar_estados, carregar_municipios
from notificar import avisar, enviar
from repository import Dynamo, SQLite, ja_visto


# Segundos de busca. O Lambda é encerrado em 240 e precisa de folga para enviar o que achou.
TEMPO_DE_BUSCA = 150


def buscar_novos(fonte, estados: list[dict], pessoas: list[dict], municipios: dict, repo,
                 fim: float, erros: list[str]) -> list[dict]:
    """Concursos da fonte que interessam a alguém e ainda não foram enviados. Anota os 'erros'."""
    listados, falhas = [], 0
    for secao in fonte.secoes(estados, any(p["incluir_nacional"] for p in pessoas)):
        try:
            listados += fonte.listar(*secao)
        except Exception as e:
            erros.append(f"{fonte.NOME}, página {secao[0]}: {e}")
            falhas += 1
            if falhas == 2:  # fora do ar: não gasta o tempo da outra fonte
                break
    if not listados and not falhas:
        erros.append(f"{fonte.NOME}: listagem vazia, o site provavelmente mudou")

    filtro = hashlib.md5(str(pessoas).encode()).hexdigest()
    candidatos = [
        c for c in listados
        if ainda_aberto(c)
        and any(resolver_regiao(c, c["Concurso"], p, municipios) != FORA for p in pessoas)
        and not ja_visto(repo.ler(c["Link"]), filtro)
    ]
    print(f"{fonte.NOME}: abrindo {len(candidatos)} de {len(listados)} notícia(s)...")

    novos, lidos = [], 0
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
        lidos += concurso["Inscrição Até"] != "-"
        avaliado = avaliar(concurso, pessoas, municipios) if ainda_aberto(concurso) else None
        if avaliado:
            novos.append(avaliado)
        else:
            agora = datetime.now(timezone.utc).isoformat()
            repo.gravar(concurso["Link"], concurso=concurso["Concurso"], descartado_em=agora, filtro=filtro)

    if len(candidatos) >= 5 and lidos < len(candidatos) / 2:
        erros.append(f"{fonte.NOME}: só {lidos} de {len(candidatos)} notícias lidas com cargos e prazo, "
                     "o site mudou ou está bloqueando")
    return novos


def tirar_repetidos(novos: list[dict], municipios: dict, repo) -> list[dict]:
    """Só compara entre fontes: na mesma fonte, dois links são dois concursos."""
    unicos, fontes = [], {}
    for concurso in novos:
        id_ = concurso["Chave"] = chave(concurso, municipios)
        fonte = id_ and (fontes.get(id_) or (repo.ler(id_) or {}).get("concurso"))
        if not fonte or fonte == concurso["Fonte"]:
            fontes[id_] = concurso["Fonte"]
            unicos.append(concurso)
        else:
            repo.gravar(concurso["Link"], concurso=concurso["Concurso"])
    return unicos


def main(event=None, context=None):
    cfg = carregar_config(UFS.split("|"))
    try:
        executar(cfg)
    except Exception as e:
        avisar(f"⚠️ Problema na busca de concursos: {e}", cfg["notificacao"])
        raise


def executar(cfg: dict) -> None:
    fim = time.monotonic() + TEMPO_DE_BUSCA
    estados, pessoas = carregar_estados(), cfg["pessoas"]

    # Soma o que todos pediram, para buscar cada estado uma vez só.
    ufs = sorted({uf for p in pessoas for uf in p["ufs"]})
    municipios = {uf: carregar_municipios(uf) for uf in ufs}
    conferir_cidades(pessoas, municipios)

    banco = cfg["banco"]
    repo = Dynamo(**banco["dynamo"]) if banco["tipo"] == "dynamo" else SQLite(banco["caminho"])

    novos, erros = [], []
    for fonte in (scraper_pci, scraper_ache):
        try:
            novos += buscar_novos(fonte, [estados[uf] for uf in ufs], pessoas, municipios, repo, fim, erros)
        except Exception as e:
            # Uma fonte fora do ar não impede o aviso da outra.
            erros.append(f"{fonte.NOME}: {e}")

    novos = tirar_repetidos(novos, municipios, repo)
    enviados = enviar(novos, cfg["notificacao"]) if novos else []
    for concurso in enviados:
        agora = datetime.now(timezone.utc).isoformat()
        repo.gravar(concurso["Link"], concurso=concurso["Concurso"], notificado_em=agora)
        if concurso["Chave"]:
            repo.gravar(concurso["Chave"], concurso=concurso["Fonte"], notificado_em=agora)
    print(f"{len(enviados)} de {len(novos)} concurso(s) enviados.")

    if erros:
        raise RuntimeError("; ".join(erros))


if __name__ == "__main__":
    main()
