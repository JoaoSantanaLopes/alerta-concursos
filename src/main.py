import sys
from config import Config
from localidades import (
    Estado,
    carregar_estados,
    carregar_municipios,
    compilar_busca,
    normalizar,
    slug_regiao,
)
from scraper_pci import (
    URL_NACIONAL,
    URL_REGIAO,
    buscar_concursos,
    compilar_area,
    filtrar_por_data,
    filtrar_relevantes,
    pre_filtrar_regiao,
    verificar_coleta,
)
from repository import criar_repositorio, filtrar_novos, salvar_notificados
from notificar import criar_notificador


def montar_fontes(estados: list[Estado], incluir_nacional: bool) -> list[tuple[str, list[str]]]:
    """Uma requisição por página regional, com todas as seções que interessam nela."""
    por_regiao = {}
    for estado in estados:
        por_regiao.setdefault(estado.regiao, []).append(estado.sigla)

    fontes = [
        (URL_REGIAO.format(regiao=slug_regiao(regiao)), siglas + [slug_regiao(regiao).upper()])
        for regiao, siglas in por_regiao.items()
    ]
    if incluir_nacional:
        fontes.append((URL_NACIONAL, ["NACIONAL"]))
    return fontes


def main(event=None, context=None):
    cfg = Config.load()

    print("Carregando estados e municípios...")
    estados = carregar_estados(cfg.regiao.ufs)
    municipios = set()
    for estado in estados:
        municipios |= carregar_municipios(estado.sigla)

    padrao_municipios = compilar_busca(municipios)
    cidades_regiao = {normalizar(c) for c in cfg.regiao.cidades} or municipios
    area = compilar_area(cfg.area.radicais, cfg.area.siglas)

    print(f"Buscando concursos em {len(estados)} estado(s)...")
    fontes = montar_fontes(estados, cfg.regiao.incluir_nacional)
    concursos = [c for url, secoes in fontes for c in buscar_concursos(url, secoes)]
    verificar_coleta(concursos, fontes)

    print("Filtrando por data...")
    concursos = filtrar_por_data(concursos)

    print("Pré-filtrando região...")
    concursos = pre_filtrar_regiao(concursos, padrao_municipios, cidades_regiao)

    if not concursos:
        print("Nenhum concurso na região.")
        return

    print("Verificando novos...")
    repo = criar_repositorio(cfg.banco)
    try:
        concursos = filtrar_novos(concursos, repo)
        if not concursos:
            print("Nenhum concurso novo.")
            return

        print(f"Verificando {len(concursos)} concurso(s) por área e região...")
        novos = filtrar_relevantes(
            concursos, padrao_municipios, cidades_regiao, area, cfg.area.exclusoes
        )

        if not novos:
            print("Nenhum concurso novo na área de interesse.")
            return

        if cfg.analise_ia.habilitado:
            from analisador import criar_analisador
            print("Analisando com IA...")
            analisador = criar_analisador(cfg.analise_ia)
            try:
                for concurso in novos:
                    concurso["Análise IA"] = analisador.analisar(concurso["Corpo"])
            finally:
                analisador.fechar()

        print(f"Enviando {len(novos)} concurso(s)...")
        notificador = criar_notificador(cfg.notificacao)
        enviados = notificador.enviar(novos)

        if enviados:
            salvar_notificados(enviados, repo)
            print(f"{len(enviados)} de {len(novos)} concurso(s) notificados com sucesso.")
        else:
            print("Nenhum concurso foi notificado com sucesso.")
    finally:
        repo.fechar()

    print("Pronto.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Erro: {e}")
        sys.exit(1)
