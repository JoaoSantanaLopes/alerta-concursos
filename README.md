# alerta-concursos

Busca concursos no PCI Concursos e no Ache Concursos, filtra por região e área de interesse, e notifica via Telegram ou Email.

## Estrutura

```
src/
├── main.py           # Orquestra tudo
├── bot.py            # Cadastro das pessoas pelo Telegram
├── config.py         # Lê e confere config.yaml e .env
├── scraper_pci.py    # Fonte: PCI Concursos
├── scraper_ache.py   # Fonte: Ache Concursos (RSS por estado)
├── pagina.py         # Acha os cargos em uma notícia
├── rede.py           # Baixa páginas, com novas tentativas
├── filtros.py        # Região, área, prazo e concursos repetidos
├── localidades.py    # Estados e municípios do IBGE
├── repository.py     # Histórico e pessoas (SQLite ou DynamoDB)
└── notificar.py      # Notificação (Telegram ou Email)
tests/                # Testes, sem acesso à rede
```

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
```

* Edite o `config.yaml` com as áreas, o canal e o banco

* Cadastre ao menos uma pessoa no banco (veja abaixo)

* Edite o `.env` com suas credenciais (tokens, senhas, chat\_id)

## Como rodar

```bash
python src/main.py
```

Testes:

```bash
python -m unittest discover -t . -s tests
```

## Pessoas

Quem recebe os avisos fica só no banco, no registro `pessoas`, com o chat ID ou e-mail de
cada um. A busca é uma só, com a soma do que todos pediram; filtro, histórico e envio são
por pessoa. No Lambda, cada um se cadastra pelo bot (veja abaixo). Para cadastrar no SQLite,
rode dentro de `src/`:

```python
from repository import SQLite

SQLite("../output/notificados.db").gravar("pessoas", pessoas={
    "<chat id>": {"lugares": {"MG": ["Belo Horizonte", "Betim"], "SP": []}, "incluir_nacional": True, "area": "TI"},
})
```

* `lugares`: os estados em que a pessoa aceitaria trabalhar e as cidades de cada um. Lista
vazia vale o estado inteiro. Um cargo com local fora deles, como "Informática (Manaus-AM)",
é descartado mesmo em concurso nacional

* `area`: o nome de uma das áreas do `config.yaml` ou as próprias regras, como
`{"radicais": ["enferm"]}`

* `salario_minimo`: opcional. Descarta o cargo que paga menos ou, se a notícia não disser
quanto ele paga, o edital em que o maior salário é menor. Sem salário informado, o concurso
continua valendo

A região é resolvida contra a lista oficial de municípios dos estados escolhidos
(API do IBGE), procurando nomes de cidade no título do concurso, no texto da
notícia e nos cargos:

* cita cidade **da** lista → entra no alerta principal

* cita cidade **fora** da lista → descartado

* **não cita cidade nenhuma** → vai para o grupo "revisar", em vez de sumir

Nomes de cidade só valem quando aparecem com maiúscula. É o que separa o
município `Datas` da palavra `datas` de um edital, sem precisar de lista de
exceções.

## O que configurar no `config.yaml`

### Áreas

Cada área vira um botão no cadastro. As que já vêm prontas foram testadas com os cargos de
centenas de concursos reais.

Use `radicais` (casam início de palavra) em vez de frases inteiras, pois isso evita
perder variações como "Analista de Sistema" no singular. Exemplo para enfermagem:

```yaml
areas:
  enfermagem:
    radicais:
      - enferm          # enfermeiro, enfermagem, enfermaria
      - obstetr
    siglas:             # casam como palavra inteira
      - ux
    ambiguas:           # contam, menos quando seguidas de outra área
      - saude           # "Agente de Saúde" entra, "Saúde Animal" não
    complementos:       # o que pode vir depois de uma palavra ambígua
      - famil           # "Saúde da Família" entra
    exclusoes:          # trechos ignorados, em último caso
      - enfermidade
```

Prefira `ambiguas` a `exclusoes`: em vez de listar cada caso errado, a regra vale
para qualquer complemento. Com "tecnologia" ambígua, "Tecnologia da Informação" entra
e "Tecnologia de Alimentos", "Tecnologias Assistivas" etc. ficam de fora. Na dúvida,
o cargo entra. Só `radicais` é necessário; as outras listas podem ficar vazias.

`exclusoes` apaga o trecho do cargo antes de procurar os radicais, então o que
sobra ainda vale.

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
  tipo: sqlite             # sqlite | dynamo
  caminho: output/notificados.db   # usado apenas se tipo=sqlite

  dynamo:                  # usado apenas se tipo=dynamo
    tabela: alerta-concursos-notificados   # chave de partição: link (String)
    regiao: sa-east-1
```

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

## Cadastro pelo bot

Quem abre o link `https://t.me/<bot>?start=<CONVITE>` escolhe a área, os lugares, se quer
nacionais e o menor salário. Para o lugar, basta uma cidade: o bot descobre o estado e oferece só ela, a região
dela (a região imediata do IBGE) ou o estado inteiro. Dá para somar outros lugares, em até 5
estados. Depois a pessoa usa `/preferencias`, `/salario`, `/pausar`, `/voltar` e `/sair`. Quem não tem
o convite não entra, e quem bloqueia o bot fica pausado.

O Telegram chama o próprio Lambda. Para ligar:

1. Defina `CONVITE` nas variáveis do Lambda (letras, números, `_` e `-`)
2. Dê ao Lambda 300 segundos de limite, para a busca de domingo
3. Crie uma Function URL pública. O programa só aceita chamadas com o segredo combinado
   com o Telegram
4. Registre a URL no Telegram com `setWebhook`, usando `bot.segredo()` em `secret_token`,
   `max_connections` 1 e `allowed_updates` com `message` e `my_chat_member`

## Como funciona

1. Soma os estados pedidos e lista os concursos deles e os nacionais em cada fonte
2. Descarta pela listagem quem está encerrado, cita cidade fora da região ou paga menos que o mínimo
3. Compara com o banco para abrir só as páginas novas; as já lidas vêm do banco
4. Abre cada notícia nova e pega cargos, prazo e texto
5. Para cada pessoa, mantém o que tem vaga na área dela e não está fora da região
6. Ignora o que já foi avisado por outra fonte (mesmo órgão e mesmo prazo)
7. Mostra o salário do cargo quando a notícia informa; senão, a faixa do edital
8. Marca com 🔄 o que é retificação, prorrogação ou reabertura
9. Envia a cada pessoa, juntando os concursos em dois grupos: "na sua região" e "revisar"
   (região não confirmada)
10. Guarda o texto e os cargos de cada notícia e quem a recebeu. Uma página só é reaberta se a
   listagem do site mostrar outro prazo, vagas, salário, nível ou título

Se uma fonte falhar ou mudar de formato, o que foi achado ainda é enviado, você recebe
um aviso no mesmo canal e a execução termina com erro.

## Agendar execução (cron)

```bash
crontab -e
```

Adicione (exemplo: a cada 4 horas):

```
0 */4 * * * cd /home/seu_usuario/rep/alerta-concursos && .venv/bin/python src/main.py
```

