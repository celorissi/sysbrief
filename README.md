# SysBrief

![Tela Inicial do SysBrief](docs/preview-inicio.png)

Dashboard de briefing diário para monitoramento de incidentes, tecnologia, notícias, finanças, vagas e clima. A aplicação usa Flask, Gunicorn e Docker e foi projetada para execução contínua em servidores e dispositivos ARM, como o Raspberry Pi.

## Recursos

- **Navegação por cadernos:** Início, NOC, Tech, Mundo, Finanças, Vagas e Clima.
- **Monitoramento:** verificações de disponibilidade e latência, incidentes de provedores e alertas de segurança.
- **Conteúdo agregado:** feeds RSS/Atom e vagas configuráveis em `config.json`.
- **Mercados:** cotação de moedas, índices e criptomoedas.
- **Clima resiliente e dinâmico:** previsão de até 15 dias com cadeia de fallback (Open-Meteo, MET Norway, `wttr.in` e cache local), busca/exclusão de cidades e sincronização do card `WEATHER (BRIEF)` na página inicial.
- **Fusos horários:** relógio mundial com referência a São Paulo (`America/Sao_Paulo`).
- **Personalização:** temas visuais, favoritos, bloco de notas e navegação rápida.
- **Atualização automática:** coleta de dados a cada 5 minutos em segundo plano.
- **Persistência resiliente:** escrita segura em `config.json` e `data/cache.json` (com tratamento contra `EBUSY` em *bind mounts* do Docker) e atualização sob demanda.

## Tecnologias

- Python 3.11
- Flask 3
- Gunicorn
- APScheduler
- Feedparser
- Docker e Docker Compose

## Estrutura do projeto

```text
sysbrief/
├── app/
│   ├── main.py              # Aplicação Flask, scheduler e endpoints
│   ├── collector.py         # Coleta de dados, fallbacks e persistência em cache
│   ├── static/
│   │   └── favicon.png      # Ícone da aplicação
│   └── templates/
│       └── index.html
├── data/
│   ├── cache.json           # Cache local em tempo de execução
│   └── favorites.json       # Favoritos do usuário
├── docs/
│   └── preview-inicio.png   # Captura da tela inicial
├── config.json              # Configuração ativa (feeds, serviços, mercados e clima)
├── config.example.json      # Modelo público de configuração inicial
├── docker-compose.yml
├── Dockerfile
└── requirements.txt
```

## Pré-requisitos

- Git
- Docker
- Docker Compose com suporte ao comando `docker compose`

## Instalação e execução

Clone o repositório:

```bash
git clone [https://github.com/celorissi/sysbrief.git](https://github.com/celorissi/sysbrief.git)
cd sysbrief
```

Se `config.json` ainda não existir no diretório, crie-o a partir do exemplo:

```bash
cp config.example.json config.json
```

Construa a imagem e execute o serviço:

```bash
docker compose up -d --build
```

A aplicação estará disponível em:

- Host local: <http://127.0.0.1:8090>
- Rede local: `http://<IP-DO-HOST>:8090`

Exemplo com o caderno de clima:

```text
[http://127.0.0.1:8090/?tab=clima](http://127.0.0.1:8090/?tab=clima)
```

## Configuração

As fontes exibidas pelo SysBrief são definidas em `config.json` (baseado em `config.example.json`).

- `weather` define a localização padrão.
- `weather_locations` define as localidades monitoradas (também gerenciáveis pela interface e pela API).
- `inicio`, `noc`, `tech`, `mundo`, `financas` e `jobs` configuram feeds, verificações e links.

Após alterar o arquivo manualmente, reconstrua ou reinicie o container para aplicar a configuração:

```bash
docker compose up -d --build
```

A coleta de dados também pode ser solicitada manualmente pela API:

```bash
curl -X POST [http://127.0.0.1:8090/api/refresh](http://127.0.0.1:8090/api/refresh)
```

## Endpoints

| Endpoint | Método | Descrição |
| --- | --- | --- |
| `/` | `GET` | Interface principal |
| `/favicon.ico` | `GET` | Favicon da aplicação |
| `/api/cache` | `GET` | Dados agregados em formato JSON |
| `/api/refresh` | `POST` | Atualização imediata do cache |
| `/api/weather/locations` | `POST` | Busca e adiciona uma nova cidade ao monitoramento |
| `/api/weather/locations/<loc_id>` | `DELETE` | Remove uma cidade monitorada |
| `/api/favorites` | `GET` | Lista de favoritos |
| `/api/favorites/toggle` | `POST` | Adiciona ou remove um favorito |
| `/api/scratchpad` | `GET`, `POST` | Obtém ou salva o bloco de notas |

## Comandos úteis

Acompanhar os logs:

```bash
docker compose logs -f --tail=50
```

Reconstruir e reiniciar:

```bash
docker compose up -d --build
```

Testar a resposta HTTP:

```bash
curl -i -s "[http://127.0.0.1:8090/?tab=clima](http://127.0.0.1:8090/?tab=clima)" | head -n 15
```

Parar o serviço:

```bash
docker compose down
```

## Execução local sem Docker

Opcionalmente, execute a aplicação diretamente no ambiente Python:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app/main.py
```

A aplicação ficará disponível em <http://127.0.0.1:8090>.