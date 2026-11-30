# SysBrief

Portal diário enxuto de briefing, NOC/incidentes e radar de vagas (Redes, Cloud, Segurança e DevOps/SRE), rodando em container no Raspberry Pi (`192.168.0.60:8090`).

## Visão Geral

* Foco na rotina diária de Infra, Cloud e NetOps sem excesso de abas estáticas ou ruído visual.
* Navegação principal via **menu lateral recolhível (`drawer`)**, mantendo a barra superior limpa (`Cadernos`, marca `SysBrief`, `Sync`, filtro rápido e `Atualizar`).
* Compatível com os temas nativos do portal (como *Emerald NOC*), preservando contraste e leitura confortável.

## Uso e Sincronização

* **Acesso local:** `http://192.168.0.60:8090`
* **Subir / recriar container:**
  ```bash
  docker compose up -d --build
Enviar alterações para o GitHub:

Bash
./git-sync.sh "mensagem da alteracao"
