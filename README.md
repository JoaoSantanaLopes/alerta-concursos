# alerta-concursos

Scraper do PCI Concursos que busca concursos por estado, filtra por região e área de interesse, e notifica via Telegram ou Email.

Opcionalmente, analisa a notícia do concurso com IA (Gemini ou Ollama local) e inclui um resumo na notificação.

## Estrutura

```
src/
├── main.py           # Orquestra tudo
├── config.py         # Carrega config.yaml e .env
├── scraper_pci.py    # Scraping do PCI Concursos
├── localidades.py    # Estados e municípios do IBGE, usados para resolver a região
├── repository.py     # Banco de dados (SQLite ou PostgreSQL)
├── notificar.py      # Notificação (Telegram ou Email)
└── analisador.py     # Análise por IA (Gemini ou Ollama)
```

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
```

* Edite o `config.yaml` com suas preferências (estados, cidades, área de interesse, canal, etc.)

* Edite o `.env` com suas credenciais (tokens, senhas, chat\_id)

## Como rodar

```bash
python src/main.py
```

## O que configurar no `config.yaml`

### Região

```yaml
regiao:
  ufs:                     # siglas do IBGE, ou "todos"
    - MG
  incluir_nacional: true   # concursos de abrangência nacional
  cidades:                 # ou "todas", para o estado inteiro
    - Belo Horizonte
    - Betim
    - Contagem
```

Você escolhe quantos estados quiser: um, vários (`ufs: [MG, SP]`) ou o país todo
(`ufs: todos`). Estados da mesma região custam uma requisição só, porque o PCI
publica uma página por região.

A região é resolvida contra a lista oficial de municípios dos estados escolhidos
(API do IBGE), procurando nomes de cidade no título do concurso, no texto da
notícia e nos cargos:

* cita cidade **da** lista → entra no alerta principal

* cita cidade **fora** da lista → descartado

* **não cita cidade nenhuma** → vai para o grupo "revisar", em vez de sumir

Com `cidades: todas`, qualquer município dos estados escolhidos conta como sendo
da sua região.

Nomes de cidade só valem quando aparecem com maiúscula. É o que separa o
município `Datas` da palavra `datas` de um edital, sem precisar de lista de
exceções.

### Área de interesse

Use `radicais` (casam início de palavra) em vez de frases inteiras, pois isso evita
perder variações como "Analista de Sistema" no singular. Exemplo para enfermagem:

```yaml
area:
  radicais:
    - enferm          # enfermeiro, enfermagem, enfermaria
    - obstetr
  siglas:             # casam como palavra inteira
    - ux
  exclusoes:          # mata falso positivo conhecido
    - enfermidade
```

`exclusoes` apaga o trecho do cargo antes de procurar os radicais, então o que
sobra ainda vale: excluir "ensino basico, tecnico e tecnologico" descarta
"Professor EBTT - Direito" mas mantém "Professor EBTT - Informática".

### Notificação

```yaml
notificacao:
  canal: telegram          # telegram | email

  email:                   # usado apenas se canal=email
    smtp_host: smtp.gmail.com
    smtp_port: 587
```

### Banco de dados

```yaml
banco:
  tipo: sqlite             # sqlite | postgres
  caminho: output/notificados.db   # usado apenas se tipo=sqlite
```

### Análise por IA (opcional)

```yaml
analise_ia:
  habilitado: false
  tipo: gemini             # gemini | ollama
  modelo: gemini-2.5-flash

  # Usados apenas quando tipo=ollama
  host: http://localhost:11434
  max_chars: 8000

  prompt: |
    Analise esta notícia...
```

A análise usa o **texto da notícia** do concurso, que já traz lista de cargos,
salários e prazos.

## O que configurar no `.env`

### Telegram (se `canal: telegram`)

| Variável    | O que colocar                                                                                           |
| ----------- | ------------------------------------------------------------------------------------------------------- |
| `BOT_TOKEN` | Token do bot do Telegram (pega com o @BotFather)                                                        |
| `CHAT_ID`   | Seu chat ID (acesse `https://api.telegram.org/bot<TOKEN>/getUpdates` depois de mandar mensagem pro bot) |

### Email (se `canal: email`)

| Variável        | O que colocar                                                                                                            |
| --------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `SMTP_USER`     | Email remetente (também usado como login SMTP)                                                                           |
| `SMTP_PASSWORD` | Senha de app do email (no Gmail, gere em [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)) |
| `EMAIL_TO`      | Email destinatário                                                                                                       |

### PostgreSQL (se `banco.tipo: postgres`)

| Variável      | Padrão | O que colocar |
| ------------- | ------ | ------------- |
| `DB_HOST`     | -      | Host do banco |
| `DB_NAME`     | -      | Nome do banco |
| `DB_USER`     | -      | Usuário       |
| `DB_PASSWORD` | -      | Senha         |
| `DB_PORT`     | `5432` | Porta         |

### Gemini (se `analise_ia.tipo: gemini`)

| Variável         | O que colocar                                                                         |
| ---------------- | ------------------------------------------------------------------------------------- |
| `GEMINI_API_KEY` | Chave da API do Gemini (grátis em [aistudio.google.com](https://aistudio.google.com)) |

### Ollama (se `analise_ia.tipo: ollama`)

Não precisa de nada no `.env`. Mas você precisa instalar o Ollama e baixar o modelo:

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull gemma3        # ou llama3.1, qwen2.5, etc.
```

O serviço sobe automaticamente via systemd. Para conferir:

```bash
systemctl status ollama
ollama list
```

## Como funciona

1. Busca os concursos dos estados escolhidos e da seção nacional no PCI Concursos
2. Remove concursos com inscrição encerrada, cancelada ou suspensa
3. Descarta pelo título quem cita cidade fora da região
4. Compara com o banco pra pegar só os novos (antes de baixar qualquer página)
5. Visita cada link restante e, numa requisição só, pega os cargos e o texto da notícia
6. Mantém quem tem vaga na área e não está fora da região
7. Se `analise_ia.habilitado: true`, analisa a notícia com a IA configurada
8. Envia em dois grupos: "na sua região" e "revisar" (região não confirmada)
9. Salva os links notificados no banco (apenas os enviados com sucesso)

## Agendar execução (cron)

```bash
crontab -e
```

Adicione (exemplo: a cada 4 horas):

```
0 */4 * * * cd /home/seu_usuario/rep/alerta-concursos && .venv/bin/python src/main.py
```

