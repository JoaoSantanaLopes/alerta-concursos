# alerta-concursos

Scraper do PCI Concursos que busca concursos por estado, filtra por região e área de interesse, e notifica via Telegram ou Email.

Opcionalmente, analisa a notícia do concurso com IA (Gemini ou Ollama local) e inclui um resumo na notificação.

## Estrutura

```
src/
├── main.py           # Orquestra tudo
├── config.py         # Carrega config.yaml e .env
├── scraper_pci.py    # Scraping do PCI Concursos
├── localidades.py    # Municípios do IBGE, usados para resolver a região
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

- Edite o `config.yaml` com suas preferências (estado, cidades, órgãos, keywords, canal, etc.)
- Edite o `.env` com suas credenciais (tokens, senhas, chat_id)

## Como rodar

```bash
python src/main.py
```

## O que configurar no `config.yaml`

### Região

```yaml
regiao:
  estado: MINAS GERAIS
  uf: MG
  cidades:
    - Belo Horizonte
    - Betim
    - Contagem
```

A região é resolvida contra a lista oficial de municípios do estado (API do IBGE),
procurando nomes de cidade no título do concurso, no texto da notícia e nos cargos.
A regra é invertida em relação a uma lista de órgãos:

- cita cidade **da** lista → entra no alerta principal
- cita cidade **fora** da lista → descartado
- **não cita cidade nenhuma** → vai para o grupo "revisar", em vez de sumir

É por isso que não existe lista de órgãos: empregadores como hospitais municipais,
fundações estaduais e consórcios intermunicipais não trazem a cidade no nome, e
seriam perdidos por qualquer lista feita à mão.

### Área de interesse

Use `radicais` (casam início de palavra) em vez de frases inteiras — é o que evita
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

A análise usa o **texto da notícia** do concurso, não o PDF do edital: o PCI serve
o PDF por JavaScript e o `robots.txt` do site bloqueia o acesso direto a ele. A
notícia já traz lista de cargos, salários e prazos.

## O que configurar no `.env`

### Telegram (se `canal: telegram`)

| Variável | O que colocar |
|---|---|
| `BOT_TOKEN` | Token do bot do Telegram (pega com o @BotFather) |
| `CHAT_ID` | Seu chat ID (acesse `https://api.telegram.org/bot<TOKEN>/getUpdates` depois de mandar mensagem pro bot) |

### Email (se `canal: email`)

| Variável | O que colocar |
|---|---|
| `SMTP_USER` | Email remetente (também usado como login SMTP) |
| `SMTP_PASSWORD` | Senha de app do email (no Gmail, gere em [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)) |
| `EMAIL_TO` | Email destinatário |

### PostgreSQL (se `banco.tipo: postgres`)

| Variável | Padrão | O que colocar |
|---|---|---|
| `DB_HOST` | - | Host do banco |
| `DB_NAME` | - | Nome do banco |
| `DB_USER` | - | Usuário |
| `DB_PASSWORD` | - | Senha |
| `DB_PORT` | `5432` | Porta |

### Gemini (se `analise_ia.tipo: gemini`)

| Variável | O que colocar |
|---|---|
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

1. Busca os concursos do estado e da seção nacional no PCI Concursos
2. Remove concursos com inscrição encerrada
3. Descarta pelo título quem cita cidade fora da região
4. Compara com o banco pra pegar só os novos (antes de baixar qualquer página)
5. Visita cada link restante e, numa requisição só, pega os cargos e o texto da notícia
6. Mantém quem tem vaga na área e não está fora da região
7. Se `analise_ia.habilitado: true`, analisa a notícia com a IA configurada
8. Envia em dois grupos: "na sua região" e "revisar — região não confirmada"
9. Salva os links notificados no banco (apenas os enviados com sucesso)

## Agendar execução

### Local (cron)

```bash
crontab -e
```

Adicione (exemplo: a cada 4 horas):

```
0 */4 * * * cd /home/seu_usuario/rep/alerta-concursos && .venv/bin/python src/main.py
```

### AWS Lambda

O mesmo código roda nos dois lugares — o que muda é só o `banco.tipo`. Local usa
`sqlite`; no Lambda use `dynamo`, porque o disco do Lambda não sobrevive entre
execuções e o SQLite perderia o histórico de notificados a cada rodada.

O handler é a própria função `main`, que aceita `event` e `context` e os ignora:

```
Handler: main.main
Runtime: python3.12
```

Setup na AWS (manual, uma vez):

1. Tabela DynamoDB `alerta-concursos-notificados`, chave de partição `link` (String),
   capacidade **provisionada** com 5 RCU / 5 WCU e auto scaling desligado — a franquia
   permanente de 25 RCU / 25 WCU do free tier só vale no modo provisionado; sob demanda
   é cobrado por requisição desde a primeira
2. Função Lambda `alerta-concursos` em `sa-east-1`, handler `main.main`, timeout 300s, memória 512 MB
3. Na role de execução, além da `AWSLambdaBasicExecutionRole`, permitir `dynamodb:GetItem` e `dynamodb:PutItem` na tabela
4. Variáveis de ambiente da função: `BOT_TOKEN` e `CHAT_ID`
5. Regra do EventBridge apontando para a função (ex.: `rate(4 hours)`)
6. Em `config.yaml`, `banco.tipo: dynamo`

Deploy automático: coloque `AWS_ACCESS_KEY_ID` e `AWS_SECRET_ACCESS_KEY` nos
secrets do repositório (Settings > Secrets and variables > Actions). Todo push na
`main` que toque em `src/`, `config.yaml` ou `requirements-lambda.txt` empacota e
republica a função via `.github/workflows/deploy.yml`.

Testar a função publicada:

```bash
aws lambda invoke --function-name alerta-concursos --region sa-east-1 /dev/stdout
```

A análise por IA fica desabilitada no Lambda — o Ollama não roda lá, e as
dependências de IA nem são empacotadas (veja `requirements-lambda.txt`). Para
usar Gemini no Lambda, acrescente `google-genai` a esse arquivo e a
`GEMINI_API_KEY` às variáveis da função.
