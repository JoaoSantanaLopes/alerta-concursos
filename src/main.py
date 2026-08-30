import sys
import pandas as pd
from config import Config
from localidades import carregar_municipios, compilar_busca, normalizar
from scraper_pci import (
    buscar_concursos,
    compilar_area,
    filtrar_por_data,
    filtrar_relevantes,
    pre_filtrar_regiao,
)
from repository import criar_repositorio, filtrar_novos, salvar_notificados
from notificar import criar_notificador


SECOES_EXTRAS = ["NACIONAL"]


def main(event=None, context=None):
    cfg = Config.load()

    print("Carregando municípios...")
    municipios = compilar_busca(carregar_municipios(cfg.regiao.uf))
    cidades_regiao = {normalizar(c) for c in cfg.regiao.cidades}
    area = compilar_area(cfg.area.radicais, cfg.area.siglas)

    print("Buscando concursos...")
    secoes = [cfg.regiao.estado] + SECOES_EXTRAS
    frames = [f for f in (buscar_concursos(s) for s in secoes) if not f.empty]
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    print("Filtrando por data...")
    df = filtrar_por_data(df)

    print("Pré-filtrando região...")
    df = pre_filtrar_regiao(df, municipios, cidades_regiao)

    if df.empty:
        print("Nenhum concurso na região.")
        return

    print("Verificando novos...")
    repo = criar_repositorio(cfg.banco)
    try:
        df = filtrar_novos(df, repo)
        if df.empty:
            print("Nenhum concurso novo.")
            return

        print(f"Verificando {len(df)} concurso(s) por área e região...")
        df_novos = filtrar_relevantes(df, municipios, cidades_regiao, area, cfg.area.exclusoes)

        if df_novos.empty:
            print("Nenhum concurso novo na área de interesse.")
            return

        if cfg.analise_ia.habilitado:
            from analisador import criar_analisador
            print("Analisando com IA...")
            analisador = criar_analisador(cfg.analise_ia)
            try:
                df_novos["Análise IA"] = [
                    analisador.analisar(row["Corpo"])
                    for _, row in df_novos.iterrows()
                ]
            finally:
                analisador.fechar()

        print(f"Enviando {len(df_novos)} concurso(s)...")
        notificador = criar_notificador(cfg.notificacao)
        df_enviados = notificador.enviar(df_novos)

        if not df_enviados.empty:
            salvar_notificados(df_enviados, repo)
            print(f"{len(df_enviados)} de {len(df_novos)} concurso(s) notificados com sucesso.")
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
