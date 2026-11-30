# SysBrief

Portal de briefing diário, monitoramento, clima e horário mundial rodando em **Flask + Gunicorn + Docker**, projetado para execução leve e contínua (inclusive em Raspberry Pi / ARM).

## Funcionalidades

- **Cadernos & Navegação Rápida:** visualizações dedicadas (`Início`, `NOC`, `Tech`, `Mundo`, `Finanças`, `Vagas` e `Clima`) com indicador da página ativa na barra superior.
- **Clima (Open-Meteo):** condições atuais, curva de temperatura, probabilidade (`%`) e volume (`mm`) de chuva, além de previsão estendida com seletor de regiões.
- **Horário Mundial & Simulador:** acompanhamento de múltiplos fusos horários em relação a **São Paulo (`America/Sao_Paulo`)**, incluindo simulador de horário e adição/remoção de fusos.
- **Cache Resiliente:** gravação atômica em `data/cache.json` (arquivo temporário + `os.replace`) e fallback em `load_cache()` para evitar erros `500` por JSON corrompido ou concorrência entre workers.

## Pré-requisitos

- **Git**
- **Docker** e **Docker Compose** (`docker compose`)

## Como clonar e usar

1. **Clone o repositório:**

```bash
git clone [https://github.com/celorissi/sysbrief.git](https://github.com/celorissi/sysbrief.git)
cd sysbrief
Suba o container com build:

Bash
docker compose up -d --build
Acesse no navegador:

Abra http://<IP-DO-HOST>:8090 (por exemplo, http://192.168.0.60:8090 ou http://127.0.0.1:8090/?tab=clima localmente).

Comandos úteis
Acompanhar logs em tempo real:

Bash
docker compose logs -f --tail=50
Reconstruir e reiniciar após alterações:

Bash
docker compose up -d --build
Testar resposta HTTP da aplicação:

Bash
curl -i -s "[http://127.0.0.1:8090/?tab=clima](http://127.0.0.1:8090/?tab=clima)" | head -n 15
Parar o serviço:

Bash
docker compose down
