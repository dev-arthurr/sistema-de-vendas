# StagePass — Sistema de Venda de Ingressos

Plataforma web de venda de ingressos com processamento assíncrono, mensageria via **RabbitMQ**, workers distribuídos com **Celery**, persistência transacional em **PostgreSQL** e containerização com **Docker e Docker Compose**.

O objetivo do sistema é suportar altos volumes de solicitações simultâneas durante a abertura de vendas, garantindo que o cliente receba resposta HTTP imediata após a reserva dos ingressos enquanto pagamento, emissão e notificação acontecem em segundo plano por meio de filas independentes.

---

## 1. Tecnologias Utilizadas

- **Linguagem e Framework Web:** Python 3.12, Django 5.1
- **Mensageria:** RabbitMQ 3.13 (com plugin Management)
- **Processamento Assíncrono:** Celery 5.4
- **Banco de Dados:** PostgreSQL 16
- **Frontend:** HTML5, CSS3 e JavaScript (Fetch API para atualização em tempo real)
- **Infraestrutura:** Docker e Docker Compose

---

## 2. Arquitetura do Sistema

A aplicação é composta por serviços independentes orquestrados via Docker Compose:

```mermaid
flowchart TB
    U["Cliente / Administrador (Navegador)"] -->|HTTP / Polling JSON| W["Aplicação Web Django (web:8000)"]
    W -->|Transações ACID + select_for_update| DB[("PostgreSQL 16 (db:5432)")]
    W -->|Publica tarefa processar_pagamento| RMQ["RabbitMQ Broker (rabbitmq:5672 / UI:15672)"]

    RMQ -->|Fila: pagamentos| WP["Worker Pagamentos (concurrency=1, escalável)"]
    RMQ -->|Fila: ingressos| WI["Worker Ingressos (concurrency=1, escalável)"]
    RMQ -->|Fila: notificacoes| WN["Worker Notificações (concurrency=1, escalável)"]

    WP -->|Atualiza status / estorna reserva| DB
    WP -->|Se aprovado: publica emitir_ingressos| RMQ

    WI -->|Emite ingressos únicos| DB
    WI -->|Publica enviar_notificacao| RMQ

    WN -->|Registra notificação e conclui compra| DB
```

### Organização Modular do Código

- `config/`: configurações do projeto Django (`settings.py`, `urls.py`) e instância Celery (`celery.py`).
- `apps/core/`: página inicial (`StagePass`), métricas gerais da vitrine e endpoint `/health/`.
- `apps/eventos/`: CRUD completo de eventos com preservação de reservas existentes e bloqueio de exclusão caso haja compras vinculadas (`on_delete=models.PROTECT`).
- `apps/compras/`: vitrine de compras, reserva atômica concorrente (`services.py`), tarefas Celery (`tasks.py`), acompanhamento em tempo real (`/compras/<codigo>/status/`) e modelos `Compra`, `Ingresso`, `Notificacao` e `ErroProcessamento`.
- `apps/dashboard/`: painel administrativo com métricas em tempo real, simulador de carga (10, 50 e 100 solicitações) e comando de benchmark (`benchmark_escalabilidade`).
- `templates/` e `static/`: interfaces HTML e scripts JS de polling (`compra_tracking.js`, `dashboard.js`).

---

## 3. Filas de Mensageria e Responsabilidades

O Celery utiliza o RabbitMQ como broker com **três filas independentes**, declaradas explicitamente em `config/settings.py`:

| Fila | Responsabilidade | Tarefa Celery | Tempo simulado | Worker dedicado |
| :--- | :--- | :--- | :--- | :--- |
| `pagamentos` | Processamento simulado do pagamento (aprovação ou recusa + estorno da reserva) | `apps.compras.tasks.processar_pagamento` | 5 a 10 segundos | `worker_pagamentos` |
| `ingressos` | Geração dos ingressos individuais com código UUID único por unidade adquirida | `apps.compras.tasks.emitir_ingressos` | 3 a 5 segundos | `worker_ingressos` |
| `notificacoes` | Registro simulado do envio de confirmação ao cliente e finalização da compra | `apps.compras.tasks.enviar_notificacao` | 1 a 2 segundos | `worker_notificacoes` |

Cada worker opera em seu próprio container e pode ser iniciado, interrompido ou replicado independentemente sem reiniciar a aplicação Django.

---

## 4. Fluxo de Processamento Assíncrono

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente
    participant D as Django (web)
    participant PG as PostgreSQL
    participant Q as RabbitMQ
    participant WP as Worker Pagamentos
    participant WI as Worker Ingressos
    participant WN as Worker Notificações

    C->>D: POST /compras/ (dados + quantidade)
    D->>PG: BEGIN + SELECT FOR UPDATE no Evento
    PG-->>D: Reserva ingressos e cria Compra (AGUARDANDO_PAGAMENTO)
    D->>Q: on_commit -> fila "pagamentos"
    D-->>C: HTTP 302 imediato -> /compras/<codigo>/

    Q->>WP: Entrega tarefa processar_pagamento
    WP->>PG: Status = PROCESSANDO_PAGAMENTO (simula 5-10s)
    alt Pagamento Aprovado
        WP->>PG: Status = PAGAMENTO_APROVADO
        WP->>Q: on_commit -> fila "ingressos"
        Q->>WI: Entrega tarefa emitir_ingressos
        WI->>PG: Status = EMITINDO_INGRESSOS (simula 3-5s)
        WI->>PG: Gera N ingressos + Status = AGUARDANDO_NOTIFICACAO
        WI->>Q: on_commit -> fila "notificacoes"
        Q->>WN: Entrega tarefa enviar_notificacao
        WN->>PG: Registra Notificacao + Status = CONCLUIDO
    else Pagamento Recusado
        WP->>PG: Status = PAGAMENTO_RECUSADO + devolver_reserva()
    end
```

### Status Persistidos da Compra

1. `AGUARDANDO_PAGAMENTO` — Compra registrada e tarefa publicada na fila `pagamentos`.
2. `PROCESSANDO_PAGAMENTO` — Worker de pagamento iniciou o processamento.
3. `PAGAMENTO_APROVADO` — Pagamento aprovado; emissão enfileirada em `ingressos`.
4. `PAGAMENTO_RECUSADO` — Pagamento recusado; fluxo interrompido e reserva devolvida ao evento.
5. `EMITINDO_INGRESSOS` — Worker de ingressos gerando os códigos únicos.
6. `AGUARDANDO_NOTIFICACAO` — Ingressos emitidos; confirmação enfileirada em `notificacoes`.
7. `CONCLUIDO` — Notificação registrada e compra finalizada.
8. `ERRO` — Falha persistente após esgotamento das 3 novas tentativas automáticas.

---

## 5. Concorrência, Tolerância a Falhas e Idempotência

- **Controle de concorrência:** a reserva utiliza `transaction.atomic()` com `Evento.objects.select_for_update()` (lock pessimista no PostgreSQL), além de `CheckConstraint`s no banco impedindo saldo negativo ou maior que o total.
- **Confirmação tardia e recuperação:** configurado com `CELERY_TASK_ACKS_LATE = True`, `CELERY_TASK_REJECT_ON_WORKER_LOST = True` e `CELERY_WORKER_PREFETCH_MULTIPLIER = 1`. Caso um worker caia abruptamente antes de concluir a tarefa, o RabbitMQ reenfileira a mensagem para outro consumidor.
- **Retries e log de erros:** cada task possui `max_retries=3` com intervalo configurável (`CELERY_RETRY_DELAY=5`). Todas as falhas são persistidas no model `ErroProcessamento`.
- **Idempotência:**
  - `processar_pagamento` verifica `pagamento_processado_em` e trava a linha com `select_for_update()`, evitando dupla cobrança.
  - `devolver_reserva()` usa a flag `reserva_devolvida` com lock transacional, impedindo devolução duplicada.
  - `emitir_ingressos` utiliza `Ingresso.objects.get_or_create` com `UniqueConstraint(compra, numero_sequencial)`.
  - `enviar_notificacao` utiliza `Notificacao.objects.get_or_create` com `OneToOneField` para `Compra`.

---

## 6. Instruções de Instalação e Execução

### Pré-requisitos

- Docker e Docker Compose v2+

### Subindo a aplicação

1. Clone o repositório e crie o arquivo `.env` a partir do exemplo (caso ainda não exista):
   ```bash
   cp .env.example .env
   ```
2. Suba todos os serviços (Django, PostgreSQL, RabbitMQ e os 3 workers Celery):
   ```bash
   docker compose up -d --build
   ```
3. Verifique se os 6 containers estão ativos:
   ```bash
   docker compose ps
   ```

### Endereços de Acesso

| Serviço / Página | URL |
| :--- | :--- |
| Página inicial (Vitrine StagePass) | http://localhost:8000/ |
| Gerenciamento de eventos (CRUD) | http://localhost:8000/eventos/ |
| Página de compra de ingressos | http://localhost:8000/compras/ |
| Lista de pedidos / acompanhamento | http://localhost:8000/compras/lista/ |
| Dashboard administrativo e simulador | http://localhost:8000/dashboard/ |
| Django Admin | http://localhost:8000/admin/ |
| RabbitMQ Management (`guest` / `guest`) | http://localhost:15672/ |

### Comandos Úteis

```bash
# Executar toda a suíte de testes automatizados
docker compose exec web python manage.py test

# Escalar workers de pagamento independentemente (ex.: 3 réplicas)
docker compose up -d --scale worker_pagamentos=3

# Ver logs dos workers em tempo real
docker compose logs -f worker_pagamentos worker_ingressos worker_notificacoes
```

---

## 7. Resultados dos Testes de Escalabilidade (1, 2 e 3 Workers)

Os testes foram executados usando o comando reproduzível `python manage.py benchmark_escalabilidade --quantidade 10` em condições equivalentes:

- **Quantidade de solicitações simultâneas:** 10 compras (1 ingresso cada)
- **Concorrência por worker:** `--concurrency=1`
- **Tempos simulados fixos:** Pagamento = `6s`, Emissão = `3s`, Notificação = `1s`
- **Taxa de aprovação:** `100%` (para manter a carga idêntica nas 3 etapas nos três cenários)
- **Workers das demais filas:** `worker_ingressos = 1`, `worker_notificacoes = 1`

### Tabela Comparativa

| Cenário (`worker_pagamentos`) | Consumidores ativos (`pagamentos`) | Enfileiramento HTTP | Tempo etapa pagamentos | Tempo total ponta a ponta | Pico na fila `pagamentos` (RabbitMQ) | Vazão etapa pagamentos | Speedup (etapa pagamentos) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1 worker** | 1 | 0,06s | **60,73s** | 64,78s | 9 ready / 1 unacked | 9,9 compras/min | 1,00x (base) |
| **2 workers** | 2 | 0,06s | **30,40s** | 37,47s | 8 ready / 2 unacked | 19,7 compras/min | **2,00x** |
| **3 workers** | 3 | 0,06s | **24,34s** | 37,47s | 7 ready / 3 unacked | 24,7 compras/min | **2,49x** |

### Análise dos Resultados

1. **Resposta HTTP imediata:** em todos os cenários, as 10 solicitações foram reservadas no PostgreSQL e publicadas no RabbitMQ em **0,06s**, sem bloquear o cliente.
2. **Ganho direto na etapa de pagamentos:** ao passar de 1 para 2 workers, o tempo de processamento dos pagamentos caiu pela metade (`60,73s` → `30,40s`, speedup de `2,00x`). Com 3 workers, caiu para `24,34s` (4 rodadas de 6s para 10 tarefas: 3+3+3+1).
3. **Deslocamento de gargalo entre filas:** com 2 e 3 workers de pagamento, o tempo total ponta a ponta estabilizou em `37,47s` porque `worker_ingressos` permaneceu com apenas **1 réplica** (`10 × 3s = 30s` sequenciais após a primeira aprovação em ~6s). Isso evidencia na prática a importância de escalar cada fila de forma independente conforme o gargalo da etapa.

Para reproduzir o benchmark no ambiente local:

```bash
docker compose exec web python manage.py benchmark_escalabilidade --quantidade 10
```

---

## 8. Roteiro de Demonstração (11 Cenários Obrigatórios)

| # | Cenário | Como demonstrar | Resultado esperado |
| :-: | :--- | :--- | :--- |
| 1 | **Compra com pagamento aprovado** | Realizar compra em `/compras/` e acompanhar `/compras/<codigo>/` | Status avança sozinho até `CONCLUIDO`, ingressos únicos emitidos e notificação registrada |
| 2 | **Compra com pagamento recusado** | Marcar *"Simular pagamento recusado"* em `/compras/` | Status vai para `PAGAMENTO_RECUSADO`, fluxo interrompido e estoque devolvido ao evento |
| 3 | **Worker desligado** | `docker compose stop worker_pagamentos` + realizar compra | Mensagem acumula na fila `pagamentos` no RabbitMQ Management (`Ready = 1`) |
| 4 | **Worker reiniciado** | `docker compose start worker_pagamentos` | Worker consome a mensagem pendente e conclui a compra sem reiniciar o Django |
| 5 | **Interrupção abrupta de worker** | Durante os 5–10s de pagamento, executar `docker compose kill -s SIGKILL worker_pagamentos` e depois `start` | Mensagem não confirmada (`Unacked`) volta para a fila e é recuperada automaticamente |
| 6 | **Múltiplos consumidores** | `docker compose up -d --scale worker_pagamentos=3` + simular 10 compras no `/dashboard/` | RabbitMQ distribui tarefas entre os 3 consumidores em paralelo |
| 7 | **Pico de demanda** | Clicar em **Simular 50 compras** ou **Simular 100 compras** em `/dashboard/` | Fila acumula no RabbitMQ, dashboard mostra pendentes e consumo gradual até concluir |
| 8 | **Falha temporária** | Na vitrine, selecionar falha na fila `pagamentos` (2 falhas antes de recuperar) | Worker falha 2x, grava em `ErroProcessamento`, faz retries automáticos e conclui na 3ª |
| 9 | **Compras simultâneas** | Evento com poucos ingressos + simulação concorrente (ou `CompraConcorrenciaTestCase`) | Lock `select_for_update` impede vender acima do estoque ou negativar saldo |
| 10 | **Reprocessamento de tarefas** | Reexecutar task concluída ou estorno (`devolver_reserva`) | Idempotência retorna `IGNORADO`/`False`, sem duplicar ingressos, notificação ou estorno |
| 11 | **Comunicação assíncrona** | Enviar compra pela vitrine ou disparar 100 compras no `/dashboard/` | Resposta HTTP retorna em milissegundos enquanto workers processam em background |
