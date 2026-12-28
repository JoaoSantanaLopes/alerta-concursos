# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Busca concursos públicos no PCI Concursos e no Ache Concursos, filtra por região, área e
salário de cada pessoa cadastrada e avisa por Telegram ou e-mail. Roda em um AWS Lambda.
Código, nomes, comentários e mensagens são em português.

## Comandos

Rodar sempre a partir da raiz: `config.yaml` é lido do diretório atual.

```bash
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m unittest discover -t . -s tests                      # todos
.venv/Scripts/python -m unittest tests.test_filtros                          # um arquivo
.venv/Scripts/python -m unittest tests.test_bot.Bot.test_cadastro_completo   # um teste
.venv/Scripts/python src/main.py                                             # busca real
```

Não há linter nem build. Os testes não acessam a rede e não precisam de `.env`.

**Cuidado com `src/main.py`:** o `config.yaml` versionado usa `banco.tipo: dynamo`, a tabela de
produção, e a execução envia mensagens de verdade às pessoas cadastradas. Para testar à mão,
trocar para `sqlite` sem commitar e cadastrar uma pessoa no banco local (exemplo no README).

## Deploy

Push na `main` que mexa em `src/`, `config.yaml`, `requirements-lambda.txt` ou no workflow
publica direto no Lambda (`.github/workflows/deploy.yml`), depois de rodar os testes.

- Dependência nova vai em `requirements.txt` **e** em `requirements-lambda.txt`. O segundo não
  tem `boto3`, que já vem no Lambda; por isso ele só é importado dentro de `Dynamo.__init__`.
- No pacote, `src/*.py` fica na raiz, junto do `config.yaml`. Os módulos se importam pelo nome
  (`from filtros import ...`), sem pacote `src`, e subpastas em `src/` não seriam copiadas.

## Arquitetura

`main.main(event)` é a entrada única do Lambda para dois fluxos:

- **Evento com `requestContext`** (Function URL, chamada pelo Telegram) → `bot.receber`: cadastro.
- **Qualquer outro** (agendamento ou terminal) → `executar`: a busca.

### Busca (`main.executar`)

1. Soma os estados de todas as pessoas, para buscar cada um uma vez só.
2. `ler_novos`, por fonte: lista, descarta o que não serve a ninguém já pela listagem e abre só as
   notícias novas ou alteradas. As demais vêm do banco.
3. Por pessoa: `filtros.avaliar` → `tirar_repetidos` → `notificar.enviar`.
4. Grava as notícias no `finally`, para um erro no meio não causar reenvio.

Erros não interrompem a busca: vão para a lista `erros`, e no fim viram um `RuntimeError`, que
avisa o dono (`CHAT_ID` ou `EMAIL_TO`) e faz a execução falhar. `TEMPO_DE_BUSCA` (200 s) existe
porque o Lambda é encerrado em 300 s.

### Fontes

`scraper_pci` e `scraper_ache` são módulos com a mesma interface, que uma fonte nova deve seguir:
`NOME`, `secoes(estados, incluir_nacional)`, `listar(*secao)` e `detalhar(concurso)`. Depois, incluir
o módulo na tupla de `executar`.

O concurso é um dict com chaves em português, que passa por todos os módulos:

- A listagem precisa trazer `Fonte`, `Concurso` (título), `Situação`, `Inscrição Até`, `Link` e `UFs`.
  `detalhar` acrescenta `Cargos` e `Corpo`.
- Valor desconhecido é `"-"`, e datas são `dd/mm/aaaa`. `UFs` vazia quer dizer concurso nacional.

### Banco (`repository.py`)

Uma tabela só, chave-valor, com três tipos de registro na mesma chave `link`:

- o link da notícia: `assinatura`, `pagina` (compactada, só com o que ela acrescenta à listagem) e
  `enviado_para`;
- `chave:...` (órgão e prazo, de `filtros.chave`): evita avisar o mesmo concurso pelas duas fontes;
- `pessoas`: todas as pessoas em um único registro. O bot lê, altera e regrava tudo, por isso o
  webhook usa `max_connections` 1.

`gravar` substitui o registro inteiro. `SQLite` e `Dynamo` têm a mesma interface, mas o DynamoDB não
aceita `float` e devolve números como `Decimal`; os testes só usam SQLite e não pegam isso.

Ao melhorar a leitura das páginas (`pagina.py` ou `detalhar`), aumentar `VERSAO_DA_LEITURA`; sem
isso, as notícias já guardadas continuam com a leitura antiga.

### Bot (`bot.py`)

O cadastro é uma máquina de estados: `pessoa["cadastro"]["passo"]` diz a pergunta atual, `responder`
guarda a resposta e avança, `perguntar` monta a próxima. As respostas só substituem as preferências
ao terminar o último passo; pessoa sem `lugares` ainda não concluiu e fica fora da busca.

- `ValueError` em `responder` é a mensagem mostrada à pessoa; um segundo argumento vira botões.
- Os botões do Telegram respondem com o próprio texto: mudar o rótulo exige mudar o que `responder` aceita.
- `receber` responde 200 mesmo com erro, senão o Telegram repete a mensagem sem parar.

### Filtros

- **Na dúvida, o concurso entra.** Sem data, salário ou cidade, ele continua valendo; sem cidade
  citada, vai para o grupo "revisar".
- `lugares` é `{UF: [cidades]}`, e lista vazia vale o estado inteiro.
- Nomes de cidade só contam com maiúscula ("Datas" é município, "datas" não). Por isso, usar
  `localidades.preparar` (preserva a caixa) nesse caso e `normalizar` nos demais.
- As áreas ficam no `config.yaml` e viram botões do bot. Cada pessoa guarda o **nome** da área, então
  renomear ou remover uma área em uso derruba o envio de todos, até o banco ser ajustado. Para corrigir falso positivo, preferir `ambiguas` a
  `exclusoes`; o README explica cada lista.
