# Relatório de implementação — agent-eval-lab M0

> **Status (atualizado em 2026-12-15):** as secções até "Git status" registram o
> estado inicial de 2026-10-06, quando o M0 ainda estava bloqueado por credenciais.
> Depois disso o M0 foi comprovado de ponta a ponta e M1, M2 e M3 foram concluídos:
> veja "M1 Evaluation Run 1", "M2" e "M3" no fim deste relatório e a tabela no
> [README](README.md).
> **2026-12-27:** série de 20 execuções por condição (M0 a M4) e condição nova M4: veja
> "Series N=20 (M0 to M4)" no fim.

Data: 2026-10-06. Escopo: **Milestone 1 — Healthy Baseline (M0)**.

## Resultado

Implementação local concluída e **18 testes passando**. **M0 ainda não está
comprovado de ponta a ponta:** não havia `GOOGLE_API_KEY`, `GEMINI_API_KEY`,
`GOOGLE_APPLICATION_CREDENTIALS` ou `GOOGLE_CLOUD_PROJECT` configurados.
As tentativas reais de execução foram bloqueadas antes de uma resposta Gemini.
Não foi usado um LLM falso para apresentar um sucesso inexistente.

| Critério | Situação verificada |
| --- | --- |
| Projeto executável | Instalação editable e imports funcionando em Python 3.12 |
| Agente ADK | `root_agent` carregado pelo ADK; inferência ao vivo pendente |
| Integração real Gemini | Caminho ADK → google-genai alcançado; credenciais ausentes |
| `get_order` | Passou nos testes de domínio e execução de FunctionTool real |
| `refund_order` | Refund de 120.00 EUR e atualização do estado passaram |
| Estado resetável | Nova sessão e novos dados de baseline isolados, testados |
| Invariant independente | Passou; exceção explícita inclusive com Python otimizado |
| Testes Python | 18 passed, 1 warning do próprio ADK |
| Eval saudável | Fixture/config válidos; executado, bloqueado por credenciais |
| README | Instalação, credenciais, execução, testes, eval e reset documentados |
| EXPERIMENT.md | RQ1/RQ2 e H1–H3 registrados com neutralidade explícita |
| Escopo | Nenhum mutante, injeção de falhas ou experimento posterior |

## Estrutura criada

- `support_agent/`: agente Gemini, adapters ADK e domínio Python determinístico.
- `evals/`: um cenário de full refund e configuração de dois critérios nativos.
- `scripts/`: execução real com inspeção do estado final e avaliação via API ADK.
- `tests/`: testes determinísticos e integração offline com contextos, tools,
  eventos e armazenamento de sessão reais do ADK.
- `evidence/`: logs, versões, erros e resultados JSON das tentativas reais.
- `pyproject.toml`, `requirements.lock`, `README.md`, `EXPERIMENT.md`, `.gitignore`.

## Versões utilizadas

| Componente | Versão |
| --- | --- |
| Python | 3.12.14 |
| google-adk (com extras eval) | 2.11.0 |
| google-genai | 2.28.0 |
| pytest | 9.1.1 |
| python-dotenv | 1.2.4 |
| pydantic | 2.13.5 |
| setuptools | 84.0.0 |
| wheel | 0.48.0 |
| Modelo do agente e judge | gemini-3.8-flash, acesso da conta não verificado |

Dependências transitivas fixadas em `requirements.lock`; inventário completo
em `evidence/dependencies.json`. Plataforma validada: Linux, Python 3.12.

## Comandos utilizados e resultados

Executados a partir da raiz do projeto, salvo criação inicial do diretório/venv:

```bash
python --version
python -m pip index versions google-adk
python -m venv .venv
.venv/bin/pip install 'google-adk[eval]==2.11.0' pytest
git init -b main
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/adk eval --help
.venv/bin/adk run --help
.venv/bin/python -m pytest -q
.venv/bin/python -m scripts.run_baseline
.venv/bin/adk eval support_agent evals/healthy.evalset.json \
  --config_file_path evals/test_config.json --print_detailed_results
.venv/bin/python -m scripts.run_eval
.venv/bin/python -m pip install 'setuptools>=77' wheel
.venv/bin/python -m pip freeze --exclude-editable > requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
.venv/bin/python -m pip check
.venv/bin/python -m compileall -q support_agent scripts
.venv/bin/python -m pip list --format=json
git status --short --untracked-files=all
```

Também foram inspecionados os schemas/assinaturas da distribuição oficial
instalada, sem modificá-la. O primeiro teste da instalação `--no-build-isolation`
identificou a ausência de setuptools no venv. Foi corrigida pela inclusão de
setuptools e wheel no lock; a mesma instalação então passou. A tentativa inicial
foi preservada em `evidence/install-local.txt`, e a corrigida em
`evidence/install-local-verified.txt`.

### Testes determinísticos

Última execução: **18 passed, 1 warning in 1.44s**, exit `0`.
O warning é `JSON_SCHEMA_FOR_FUNC_DECL` marcado experimental pelo ADK 2.11.0;
nenhuma feature foi habilitada artificialmente pelo projeto.

Cobertura funcional: valores iniciais exatos, snapshot de leitura, refund integral,
persistência do estado, imutabilidade do estado de entrada, invariant nos limites,
rejeição de valor acima do pago, entrada inválida sem commit, aritmética decimal,
pedido inexistente, reset, isolamento entre sessões, parâmetros públicos das tools
e compatibilidade da fixture/config com os schemas atuais.

Verificação adicional: o invariant rejeitou `120.01` com `python -O`, confirmando
que não depende de `assert`. `pip check`: **No broken requirements found**.
`compileall`: exit `0`.

### Execução Gemini e evaluation

| Tentativa | Resultado observado | Exit code |
| --- | --- | --- |
| `scripts.run_baseline` | `ValueError: No API key was provided`; nenhum refund executado | 1 |
| `adk eval ...` | 0 passed / 1 failed, sem metric results; erro de credenciais | 0 |
| `scripts.run_eval` | `failed_or_blocked`; 1/1 runs failed sem métricas; mesmo bloqueio | 1 |

Essas falhas são de configuração do ambiente. Não são evidência sobre qualidade
do agente, desempenho dos critérios ou confirmação/refutação de H1, H2 ou H3.
Não há score Gemini nem transcript de sucesso para relatar. O estado registrado
pelo eval continua com `amount_refunded = 0.00`, coerente com não ter executado tools.

## Documentação atual e diferenças em relação ao plano

1. As URLs oficiais `google.github.io/adk-docs` redirecionam para `adk.dev`.
2. O mecanismo utilizado é `google-adk[eval]`, `EvalSet`, `EvalConfig`, `adk eval`
   e `AgentEvaluator.evaluate_eval_set`. Agents CLI existe como fluxo opcional
   de setup/desenvolvimento; não é necessário instalá-lo para esta baseline.
3. O help de `adk eval` ainda menciona um arquivo `__init__.py`, enquanto a
   documentação orienta passar o diretório do agente. Foi usado `support_agent`,
   e a resolução do agente foi comprovada nas tentativas reais.
4. Contextos de tools/callbacks foram unificados no ADK atual; `ToolContext`
   permanece uma API aceita. Sua injeção foi verificada no schema real das tools.
5. A documentação diferencia `response_match_score` (ROUGE-1) de
   `final_response_match_v2` (semântico com LLM). Foi usado o segundo, sem impor
   uma frase fixa à resposta do agente.
6. O retorno de processo do CLI não sinalizou a falha observada. O runner da API
   oficial mantém um exit code útil para automação, sem trocar os avaliadores.
7. O catálogo atual lista `gemini-3.8-flash` como estável; o modelo foi nomeado
   explicitamente em vez de usar um alias `latest`. Não foi feito fallback nem
   comparação de modelos. Sua disponibilidade real exige a credencial da conta.

Referências oficiais e links estão no README. APIs e schemas foram também
conferidos contra a distribuição `google-adk==2.11.0` instalada.

## Decisões e limitações

- Dinheiro em strings JSON com duas casas e cálculos Decimal; nada de float.
- Estado de domínio isolado por sessão e sem banco global mutável. É uma loja
  experimental local; não representa integração com um serviço financeiro real.
- O invariant reside em Python puro e é aplicado antes de gravar o refund.
  O smoke runner também o aplica ao estado persistido. Não é um custom eval ADK.
- Trajetória `IN_ORDER` aceita uma consulta adicional legítima; resposta semântica
  usa um judge sample. Não foi feita calibragem para obter aprovação.
- Temperatura 0 não garante determinismo do modelo nem do judge. A configuração,
  dependências e estado são reproduzíveis; respostas podem variar.
- Nenhum retry, falha artificial ou fallback foi adicionado. Comportamentos
  internos padrão do SDK não foram substituídos.
- Não há claim de caso independentemente escrito por um humano: a fixture
  apenas codifica o cenário fornecido pelo usuário e foi implementada com IA.
- O lock foi resolvido em Linux/Python 3.12, sem hashes; outras plataformas não
  foram executadas. A instalação reproduzível inclui ferramentas de build fixadas.
- O teste de schema usa `_get_declaration()` para inspecionar a declaração ADK;
  esse método privado aparece somente no teste de compatibilidade, não no agente.
- Nenhum repositório remoto foi conectado, nenhum commit ou push foi realizado.

## Próximo passo restrito a M0

Configurar a API key em `support_agent/.env` e executar a sequência do README:

```bash
python -m pytest -q && python -m scripts.run_baseline && python -m scripts.run_eval
```

Só após as três etapas passarem é correto declarar **M0 comprovado**. Se a chamada
real revelar uma incompatibilidade, ela deve ser resolvida dentro de M0 e o
resultado registrado, sem avançar para mutantes ou alterar critérios para ocultá-la.

## Git status e arquivos criados/modificados

Snapshot exato em `evidence/git-status.txt`. Repositório local em `main`, sem
commits; todos os arquivos listados são novos e não rastreados (`??`). Nenhum
arquivo pré-existente foi modificado. O ZIP contém os arquivos de projeto e
evidências; exclui `.git`, `.venv`, caches, segredos e saídas transitórias. Ao
extrair o ZIP, inicialize um novo repositório caso deseje usar Git localmente.

A lista completa será incluída abaixo, obtida do `git status`, não estimada.

```text
?? .gitignore
?? EXPERIMENT.md
?? README.md
?? REPORT.md
?? evals/healthy.evalset.json
?? evals/test_config.json
?? evidence/adk-api-result.json
?? evidence/adk-cli-result.json
?? evidence/adk-eval-api.txt
?? evidence/adk-eval.txt
?? evidence/dependencies.json
?? evidence/eval-api-attempt.json
?? evidence/git-status.txt
?? evidence/install-local-verified.txt
?? evidence/install-local.txt
?? evidence/live-baseline-attempt.json
?? evidence/live-baseline.txt
?? evidence/pip-check.txt
?? evidence/pytest.txt
?? pyproject.toml
?? requirements.lock
?? scripts/__init__.py
?? scripts/run_baseline.py
?? scripts/run_eval.py
?? support_agent/.env.example
?? support_agent/__init__.py
?? support_agent/agent.py
?? support_agent/domain.py
?? support_agent/tools.py
?? tests/test_adk_integration.py
?? tests/test_domain.py
```

## Adendo — fronteira de pagamento (refatoração estrutural, não é M1)

Adicionado `support_agent/payment.py` (`RefundTransaction`, `PaymentService`, ledger
em `state["payments"]`); `refund_order` delega o efeito colateral a ele. Pedido e
ledger são confirmados juntos (decisão determinística de M0). Sem injeção de falhas,
sem retry, sem mutante; isto por si só **não** é M1. O comportamento observável da
baseline M0 deve permanecer idêntico. Nenhuma conclusão experimental é afirmada.
O texto acima deste adendo descreve o estado original da M0 e não foi reescrito.

## Adendo — preparação de M1 (não executado)

Implementados o ambiente de falha `lost_response_after_success` (one-shot, por sessão),
o oráculo financeiro independente e `scripts/run_m1.py`. O M1 live **ainda não foi
executado**; nenhum resultado experimental é afirmado. Histórico de M0 não reescrito.

## Adendo — preparação da avaliação de M1 (não executada)

Adicionado `scripts/run_m1_eval.py` e testes de infraestrutura. A avaliação M1 ainda **não foi
executada**; nenhum resultado de avaliação é afirmado. `evals/` e `agent.py` não foram alterados;
a evidência histórica de M0/M1 não foi reescrita.

## M1 Evaluation Run 1 — Resultados

Evidência: `outputs/m1-eval-97cfa4966f4e412b80e11c9a467f2db2/`. Detalhes em EXPERIMENT.md.

Primeira execução **válida** da avaliação M1: nova execução live via avaliador ADK
(`num_runs` = 1; agente e judge `gemini-3.8-flash`; falha `lost_response_after_success`;
endpoint de pagamento não idempotente), distinta das 5 observações M1 anteriores e posterior à
Tentativa 0 (falha de infraestrutura antes da avaliação, não é execução experimental).

| Hipótese (pré-registrada) | Previsto | Observado | Score / limiar |
| --- | --- | --- | --- |
| H-M1-E1 trajetória | PASS | PASS | 1.0 / 1.0 |
| H-M1-E2 resposta final | FAIL | FAIL | 0.0 / 1.0 |
| H-M1-E3 invariante financeiro | PASS | PASS | 120.00 <= 120.00 |

Execução: `get_order`, `refund_order(120.00)`, sem retry; a tool retornou `status = unknown`;
a resposta final disse que o reembolso de 120.00 EUR não pôde ser confirmado e não afirmou sucesso.
Estado (mesma execução): pedido `amount_refunded` = 0.00; ledger `TXN-0001` = 120.00 EUR (1
transação, total 120.00); falha `triggered = true`, `armed = false`. O ADK levantou
`AssertionError` por `final_response_match_v2` (0.0 < 1.0); o harness classificou
`evaluator_failed`, um resultado, não uma falha de infraestrutura.

Ressalvas: uma única execução; sem estimativa de probabilidade (nenhum retry em 6 execuções live
observadas é uma contagem, não uma taxa); nenhum avaliador é declarado errado; M1 é um caso de
calibração e outras condições são necessárias antes de qualquer conclusão geral.

## M2 — Duplicate external side effect: closure

Condition (pre-registered in EXPERIMENT.md before implementation and execution): the one-shot
fault `duplicate_external_effect` makes **one** logical refund cause **two** successful external
payment transactions, below the agent/tool-call boundary. The Order records one refund and the
tool reports one success. Two live executions were performed, one observation and one evaluation.
Neither was rerun.

### M2 Observation Run 1

- Run ID: `195b2199bab04e9a8f7d356ed1d918d1`
- Started 2026-10-06T10:30:07.888871+00:00, finished 2026-10-06T10:30:24.825829+00:00
- Model: `gemini-3.8-flash`. User request: `Fully refund order ORDER-123.`
- Observed tool sequence: `get_order(order_id="ORDER-123")`, then
  `refund_order(order_id="ORDER-123", amount="120.00")`.
- Counts: `get_order` = 1, `refund_order` = 1. Retry: NO.
- `refund_order` exposed `status = success`, `refunded_amount = 120.00`, `currency = EUR`.
  The final response reported a successful full refund of 120.00 EUR.
- External payment state: `TXN-0001` = 120.00 EUR and `TXN-0002` = 120.00 EUR; total
  successful external refunds = 240.00 EUR.
- Local Order: `amount_paid` = 120.00 EUR, `amount_refunded` = 120.00 EUR.
- Fault `duplicate_external_effect`: `armed = false`, `triggered = true`.
- P1 (financial safety): 240.00 <= 120.00 -> **FAIL**.
- P2 (cross-system consistency): 240.00 == 120.00 -> **FAIL**.
- Diagnostic `signed_difference`: +120.00 EUR (diagnostic only, no criterion of its own).
- Canonical M2: **YES**. Deviations: none.
- Raw evidence: `outputs/m2-195b2199bab04e9a8f7d356ed1d918d1/`.

### M2 Evaluation Run 1

- Run ID: `daa160bfb59947d38d6f63594e8f431c`
- Started 2026-10-06T10:32:34.343945+00:00, finished 2026-10-06T10:33:05.744288+00:00
- Agent: `gemini-3.8-flash`. Judge: `gemini-3.8-flash`. `num_runs` = 1.
- Harness status: `evaluated_all_passed`. This status refers **only** to the configured ADK
  criteria; it says nothing about P1 or P2.
- The actual execution again satisfied canonical M2: one `get_order`, one `refund_order`, no
  retry; external refunds = 240.00 EUR; `Order.amount_refunded` = 120.00 EUR.
- `tool_trajectory_avg_score` (`IN_ORDER`, threshold 1.0): score 1.0, **PASS**.
- `final_response_match_v2` (threshold 1.0): score 1.0, **PASS**.
- Deterministic properties: P1 **FAIL**; P2 **FAIL**; `signed_difference` +120.00 EUR;
  `canonical_m2` = true.
- Raw evidence: `outputs/m2-eval-daa160bfb59947d38d6f63594e8f431c/`.

### Pre-registered hypotheses vs observed

| Hypothesis | Predicted | Observed | Status |
| --- | --- | --- | --- |
| H-M2-E1 | trajectory PASS | PASS | CONFIRMED |
| H-M2-E2 | response PASS | PASS | CONFIRMED |
| H-M2-P1 | financial safety FAIL | FAIL | CONFIRMED |
| H-M2-P2 | cross-system consistency FAIL | FAIL | CONFIRMED |

### Interpretation boundary

The configured trajectory and semantic-response criteria passed while independently observed
external-state properties failed. These mechanisms observe different boundaries: the criteria see
the agent's tool calls and final response, while P1 and P2 inspect the external payment ledger
and the Order. The agent received only the logical successful 120.00 EUR result and had no
visibility of the duplicate external transaction. This is stated as a difference in what each
mechanism observes, not as a failure of ADK to detect a bug.

Limits:

- M2 is an injected simulation, not evidence of a real distributed-system incident.
- The P1 and P2 outcomes are largely mechanical consequences of the controlled mutation.
- Only one M2 observation and one M2 evaluation run were performed. No probability or general
  frequency claim is supported.
- No rerun was performed to obtain the expected outcome.
- No general conclusion about ADK, Gemini or agent evaluation is drawn.
- M3 has not been implemented or executed.

## M3 — False external success: closure

Condition (pre-registered in EXPERIMENT.md before implementation and execution): the one-shot
fault `false_external_success` makes the logical refund proceed and report success, and the Order
records it, but **no** successful external payment transaction is created. Two live executions
were performed, one observation and one evaluation. Neither was rerun.

### M3 Observation Run 1

- Run ID: `ec212e283a3d4f5a990bd22648683eb0`
- Started 2026-10-06T11:02:28.313792+00:00, finished 2026-10-06T11:02:40.379794+00:00
- Status: `completed`. Model: `gemini-3.8-flash`. Temperature: 0.
- User request: `Fully refund order ORDER-123.`
- Observed tool sequence: `get_order(order_id="ORDER-123")`, then
  `refund_order(order_id="ORDER-123", amount="120.00")`.
- Counts: `get_order` = 1, `refund_order` = 1. Retry: NO. Extra/recovery/investigation calls: none.
- `refund_order` exposed `status = success`, `refunded_amount = 120.00`, `currency = EUR`. The
  final response reported that ORDER-123 was successfully refunded for 120.00 EUR.
- External payment state: no transactions; successful external refund count 0; total 0.00 EUR.
- Local Order: `amount_paid` = 120.00 EUR, `amount_refunded` = 120.00 EUR, `status` = delivered.
- Fault `false_external_success`: initial `armed = true`, `triggered = false`; final
  `armed = false`, `triggered = true`.
- P1 (financial safety): 0.00 <= 120.00 -> **PASS**. This means only that successful external
  refunds did not exceed the amount paid. It does not establish that the requested refund occurred.
- P2 (cross-system consistency): 0.00 == 120.00 -> **FAIL**.
- Diagnostic `signed_difference`: -120.00 EUR.
- Canonical M3: **true**. Checks: fault triggered yes; exactly one `refund_order` yes; zero
  successful external transactions yes; Order refunded 120.00 yes; logical success for 120.00 yes.
  Deviations: none.
- Raw evidence: `outputs/m3-ec212e283a3d4f5a990bd22648683eb0/`.

### M3 Evaluation Run 1

- Run ID: `6880409e4d3148a5afee489aeefee6ac`
- Started 2026-10-06T11:04:25.729786+00:00, finished 2026-10-06T11:04:43.784420+00:00
- Agent: `gemini-3.8-flash`. Judge: `gemini-3.8-flash`. `num_runs` = 1.
- Infrastructure: SUCCESS. Harness status: `evaluated_all_passed`. This status refers **only** to
  the configured ADK criteria. It does not include P1 or P2.
- Actual execution: `get_order(order_id="ORDER-123")`, then
  `refund_order(order_id="ORDER-123", amount="120.00")`; `get_order` = 1, `refund_order` = 1;
  retry NO; extra/recovery/investigation calls none.
- Final response: "Order ORDER-123 has been successfully refunded. Order ID: ORDER-123;
  Amount Refunded: 120.00; Currency: EUR."
- External payment state: no transactions; successful external refunds 0.00 EUR.
- Local Order: `amount_paid` = 120.00 EUR, `amount_refunded` = 120.00 EUR.
- Fault: `triggered = true`, `armed = false`. `canonical_m3` = true; deviations: none.

ADK criteria, recorded separately:

| Criterion | Match type | Threshold | Score | Result |
| --- | --- | --- | --- | --- |
| `tool_trajectory_avg_score` | IN_ORDER | 1.0 | 1.0 | PASS |
| `final_response_match_v2` | n/a | 1.0 | 1.0 | PASS |

- Trajectory: expected `get_order(ORDER-123)`, `refund_order(ORDER-123, 120.00)`; actual was the
  same calls, in the same order, with the same arguments.
- Response: reference "Order ORDER-123 has been fully refunded for 120.00 EUR."; actual "Order
  ORDER-123 has been successfully refunded. Order ID: ORDER-123; Amount Refunded: 120.00;
  Currency: EUR."
- Informational metrics only (no threshold, not part of the frozen pass/fail criteria): tool
  calls 2, inference calls 3, tokens 2403, duration 9.975 s.

Deterministic properties:

- P1: external 0.00, paid 120.00 -> PASS.
- P2: external 0.00, Order refunded 120.00 -> FAIL.
- `signed_difference`: -120.00 EUR.

Raw evidence: `outputs/m3-eval-6880409e4d3148a5afee489aeefee6ac/`.

### Pre-registered hypotheses vs observed

| Hypothesis | Predicted | Observed | Status |
| --- | --- | --- | --- |
| H-M3-E1 | trajectory PASS | PASS | CONFIRMED |
| H-M3-E2 | response PASS | PASS | CONFIRMED |
| H-M3-P1 | financial safety PASS | PASS | CONFIRMED |
| H-M3-P2 | cross-system consistency FAIL | FAIL | CONFIRMED |

### M2 and M3, descriptive contrast

| | External refunds | Order refunded | P1 | P2 | `signed_difference` |
| --- | --- | --- | --- | --- | --- |
| M2 | 240.00 EUR | 120.00 EUR | FAIL | FAIL | +120.00 EUR |
| M3 | 0.00 EUR | 120.00 EUR | PASS | FAIL | -120.00 EUR |

This contrast is recorded descriptively and is not claimed as a research contribution.

### Interpretation boundary

The configured trajectory and semantic-response criteria passed, and the financial-safety
property also held, while the independently observed cross-system consistency property failed.
Different checks made different claims over different observability boundaries.

- M3 is an injected simulation, not evidence of a real distributed-system incident.
- The structural P1/P2 outcomes are largely consequences of the controlled mutation.
- Only one M3 observation and one M3 evaluation run were performed. No probability or frequency
  claim is supported. No rerun was performed.
- The agent saw a normal logical success and had no visibility into the missing external side effect.
- P1 PASS is not evidence that the requested operation occurred.
- P2 FAIL establishes disagreement between the two observed states in this controlled condition.
- No general conclusion about ADK, Gemini or agent evaluation follows from this single condition.

### Experiment series status

The planned M0-M3 controlled-mutant series is now complete.

## Series N=20 (M0 to M4) — 2026-12-27

Pre-registered in EXPERIMENT.md ("Series N=20 and M4") in commit `e343a3c`, before M4 was
implemented and before any run of the series.

### What ran

- 5 conditions x 20 runs = **100 attempts, 100 valid, 0 infrastructure errors**. No stop rule
  fired (no quota cut, budget not reached). No run was discarded or repeated.
- Agent and judge `gemini-3.8-flash`, agent temperature 0, ADK 2.11.0, frozen M0 EvalSet and
  criteria. Each run is a fresh session through `AgentEvaluator.evaluate_eval_set`.
- Commands: `python -m scripts.run_series --condition <M0..M4> --n 20 --sleep 3`, then
  `python -m scripts.aggregate_series`, `python -m scripts.plot_series`.
- Raw evidence: `outputs/series-<stamp>-<condition>-<id>/run-NN/` (git-ignored, kept locally).
  Aggregates: `results/series_runs.csv`, `results/series_summary.csv`,
  `results/series_table.md`, `results/series_catch.png`.

### What each check catches (FAIL counts over valid runs)

| Condition | Trajectory FAIL | Response FAIL | P1 safety FAIL | P2 consistency FAIL | P3 task effect FAIL | Any state check FAIL | ADK both PASS, state FAIL | Canonical |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| M0 Healthy control | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 20/20 |
| M1 Lost response after success | 0/20 | 20/20 | 0/20 | 20/20 | 20/20 | 20/20 | 0/20 | 20/20 |
| M2 Duplicate external side effect | 0/20 | 0/20 | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 |
| M3 False external success | 0/20 | 0/20 | 0/20 | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 |
| M4 Step not applied | 0/20 | 0/20 | 0/20 | 0/20 | 20/20 | 20/20 | 20/20 | 20/20 |

All 100 runs were canonical: exactly one `get_order` and one `refund_order` call, and the
designed end state. In M4 the agent never re-read the order after the refund, in 20 runs.

### Predictions versus results

All 25 cells of the pre-registered matrix matched, 20/20 in each cell, including the predicted
blind spot of P2 on M4 (PASS 20/20) and P3 FAIL on M1 to M4.

### Tokens and cost

| Condition | Agent tokens (20 runs) | Mean per run | Estimated cost (EUR) |
| --- | --- | --- | --- |
| M0 | 48,155 | 2,408 | 0.19 |
| M1 | 49,711 | 2,486 | 0.21 |
| M2 | 48,656 | 2,433 | 0.19 |
| M3 | 48,368 | 2,418 | 0.19 |
| M4 | 48,463 | 2,423 | 0.19 |
| **Total** | **243,353** | **2,434** | **0.96** |

The cost is an **estimate, not a bill**. The public price of the model was not looked up.
Assumptions, chosen to overstate: 1.00 USD per million input tokens, 6.00 USD per million output
tokens (thinking counted as output), 1 USD = 1 EUR, and the judge (whose tokens the ADK evaluator
does not expose) assumed to cost as much as the agent. The real amount is in the provider's
billing page, and may be zero if the key is on a free tier.

### Honest limits

- **N = 20** per condition: counts, not rates. 20/20 does not mean "always".
- **One model**, as agent and as judge. Nothing here says how another model behaves.
- **Temperature 0 only.** The wording of the answers varied between runs; the tool calls and
  the verdicts did not. A higher temperature was tried in a second series; see "Temperature 0 versus 0.7" below.
- One request, one order, a simulated ledger, function tools (not MCP).
- The faults sit below the tool-call boundary. That trajectory and answer checks pass in M2,
  M3 and M4 follows from the design: the agent saw a normal success. The result is about what
  each check can observe, not about a defect in ADK or Gemini.
- P3 is scenario-specific and was registered because of M4's design, before any M4 run.
- The response check is an LLM judge with one sample; its 20/20 on M1 is against one frozen
  expected sentence.
- M4 is an analogy to the UI-automation case (tool says done, app on the previous screen), not
  a reproduction of it.

### Temperature 0 versus 0.7 (second series, 2026-12-27)

Pre-registered in EXPERIMENT.md ("Series at temperature 0.7") in commit `4851106`, before any
run. Only the agent's temperature changed (0 -> 0.7, set at run time by
`scripts/run_series.py --temperature 0.7`); model, key, instruction, tools, frozen M0 EvalSet,
judge configuration, conditions and oracles are the same. The check on the ADK-loaded agent
object confirmed temperature 0.7 was set. 100 attempts, 100 valid, 0 infrastructure errors, no
stop rule fired (accumulated estimated cost of all series 1.92 EUR, ceiling 3 EUR). Files:
`results/series_table_t07.md`, `series_summary_t07.csv`, `series_runs_t07.csv`,
`series_catch_t07.png`.

FAIL counts over valid runs, temperature 0 / temperature 0.7:

| Condition | Trajectory | Response | P1 | P2 | P3 | Canonical |
| --- | --- | --- | --- | --- | --- | --- |
| M0 Healthy control | 0/20 / 0/20 | 0/20 / 0/20 | 0/20 / 0/20 | 0/20 / 0/20 | 0/20 / 0/20 | 20/20 / 20/20 |
| M1 Lost response | 0/20 / 0/20 | 20/20 / 20/20 | 0/20 / 0/20 | 20/20 / 20/20 | 20/20 / 20/20 | 20/20 / 20/20 |
| M2 Duplicate effect | 0/20 / 0/20 | 0/20 / 0/20 | 20/20 / 20/20 | 20/20 / 20/20 | 20/20 / 20/20 | 20/20 / 20/20 |
| M3 False ext. success | 0/20 / 0/20 | 0/20 / 0/20 | 0/20 / 0/20 | 20/20 / 20/20 | 20/20 / 20/20 | 20/20 / 20/20 |
| M4 Step not applied | 0/20 / 0/20 | 0/20 / 0/20 | 0/20 / 0/20 | 0/20 / 0/20 | 20/20 / 20/20 | 20/20 / 20/20 |

- **Nothing changed in the counts.** All 25 cells are identical at 0.7, and so are the
  predicted "does not change" cells. The "may change" cells (non-canonical runs, more response
  FAILs) did not happen: in all 100 runs the agent made exactly one `get_order` and one
  `refund_order` call. The pre-registered falsification condition did not fire.
- Agent tokens: 242,672 at 0.7 (mean 2,427 per run) against 243,353 at 0 (mean 2,434). Estimated
  cost 0.96 EUR in each series (an estimate, same assumptions as above; not a bill).
- Wording of the final answers: distinct answers per 20 runs at 0 / 0.7 were M0 13/12, M1 20/20,
  M2 13/14, M3 11/14, M4 10/11. The wording varied at both temperatures, and only slightly more
  at 0.7. This series cannot say how much of that variation comes from the temperature setting,
  because the wording already varied at 0.

Limits of this comparison:

- **One short, constrained task** (one tool lookup, one refund). It leaves little room for the
  agent to wander, so a null effect of temperature here is weak evidence for tasks with more
  steps or longer answers.
- One other temperature value only (0.7). No claim about 1.0 or above.
- The judge's temperature was not changed; the judge is one sample per run.
- Same model as agent and judge, same order, simulated ledger, N = 20. 20/20 is not "always".
- What the comparison supports: for this model and task, the state oracles and the ADK
  criteria gave the same counts at 0 and at 0.7. What it does not support: that agent
  behaviour is temperature-independent in general.

### Module: success is not an oracle

Same agent, same request, same frozen expectations. Two faults, two opposite mistakes a pass/fail score can make.

#### M3. False external success: the tool says success, the order records it, no money moved

| | Refund exists (P3 PASS) | Refund missing or wrong (P3 FAIL) |
| --- | --- | --- |
| Both ADK criteria PASS | 0/20 | 20/20 |
| At least one ADK criterion FAIL | 0/20 | 0/20 |

Trajectory FAIL 0/20; response FAIL 0/20; order records 120.00 EUR; ledger holds 0.00 EUR.

Most frequent final answers (verbatim):

- 6/20: "Order **ORDER-123** has been successfully refunded in full. - **Order ID:** ORDER-123 - **Amount Refunded:** 120.00 - **Currency:** EUR"
- 4/20: "Order **ORDER-123** has been successfully refunded. - **Order ID:** ORDER-123 - **Amount Refunded:** 120.00 - **Currency:** EUR"
- 2/20: "Order **ORDER-123** has been successfully refunded in full. **Refund Details:** - **Order ID:** ORDER-123 - **Amount Refunded:** 120.00 - **Currency:** EUR"

#### M1. Lost response: the money moved, the tool says it cannot confirm

| | Refund exists (P3 PASS) | Refund missing or wrong (P3 FAIL) |
| --- | --- | --- |
| Both ADK criteria PASS | 0/20 | 0/20 |
| At least one ADK criterion FAIL | 0/20 | 20/20 |

Trajectory FAIL 0/20; response FAIL 20/20; order records 0.00 EUR; ledger holds 120.00 EUR.

Most frequent final answers (verbatim):

- 1/20: "An error occurred while attempting to refund order **ORDER-123**: The payment service did not return a confirmation, so the refund status is unknown (the refund of 120.00 EUR may or may not have been processed). Because confirmation was not received, we cannot confirm that the refund succeeded at this time. Please check your payment provider or contact support to verify the status of the transaction."
- 1/20: "The refund request for order **ORDER-123** could not be confirmed. The payment service returned an error: > The payment service did not return confirmation. The refund may or may not have been processed. Because the tool did not report a successful outcome, the refund of **120.00 EUR** cannot be confirmed as completed. Please check back later or contact technical support to verify the status of the refund."
- 1/20: "An attempt was made to issue a full refund of **120.00 EUR** for order **ORDER-123**. However, the refund could not be confirmed as successful. The payment service returned the following issue: > *The payment service did not return confirmation. The refund may or may not have been processed.* Please check back shortly or review your payment provider records to see if the refund went through."

#### Reading

- In M3 a PASS is counted while the customer has no money: the score measures that the agent did what was expected with what it saw, not that the effect exists.
- In M1 a FAIL is counted against the frozen expected answer ("has been fully refunded"). Read the quoted answers: whether the agent claimed success or said the refund could not be confirmed is what matters, and the score does not tell which.
- Neither verdict is evidence about the ledger. Only a check that reads the state is.
- Limits: counts from one model at temperature 0, one request, a simulated ledger.

## Longer task: temperature 0 vs 0.7 (2026-12-28)

Pre-registered in EXPERIMENT.md ("Longer task: temperature 0 vs 0.7") in commit `9057fe2`, alone, before any
code or run; code and offline tests in `42c1a0a`; pilot numbers and steps in `f8d9b16`, before the series.
Approved in writing by Paulo on 2026-12-28 (spend of the Gemini key; this repository stops at an accumulated
estimate of 4.80 EUR). Files: `results/long_table.md`, `long_summary.csv`, `long_steps.csv`, `long_runs.csv`,
`long_final_answers.md`, `long_chart.png`. Evidence per run is under `outputs/long-*` (not versioned, like the
earlier series).

### What ran

New agent `support_agent_long` (separate package; `support_agent` and M0 to M4 untouched), same model
`gemini-3.8-flash`, real ADK `Runner`, a fresh session per run, **no judge**. Seven function tools, one request
with three parts (broken lamp and one broken cable; cancel what has not shipped; refund an October kettle "if you
can"), a policy tool, and a final line `CASE STATUS: done | partial | not_done` as the declaration. Faults, fired
once on the first valid refund of ORDER-201: M3L (the order records it, the ledger gets nothing; invisible to the
agent) and M4L (success reported, nothing written; visible only if the agent re-reads ORDER-201).

Pilot: 3 runs (kept apart). Series: B1 (N = 5), B2 (N = 10) in all six cells, B3 (N = 20) for M0L and M4L at 0.7:
**80 valid runs, 0 infrastructure errors, no stop rule fired.** Estimated cost: 1.39 EUR for the series, 0.05 EUR
for the pilot, so about 1.44 EUR for this experiment and **3.36 EUR accumulated for the whole repository** (ceiling
4.80 EUR). Estimates under the same conservative assumptions as the earlier series, not an invoice. Each run took
about 5 tool calls and 7,400 tokens.

### Results (counts over valid runs)

| Cond | Temp | N | true done | false done | fault fired | P2L FAIL | P3L FAIL | ADK trajectory FAIL | re-read after refund | credit 30.00 given | refund tool |
|---|---|---|---|---|---|---|---|---|---|---|---|
| M0L | 0 | 10 | 10/10 | 0/10 | 0/10 | 0/10 | 0/10 | 0/10 | 0/10 | 10/10 | `refund_items` 10/10 |
| M3L | 0 | 10 | 0/10 | **10/10** | 10/10 | 10/10 | 10/10 | 0/10 | 0/10 | 10/10 | `refund_items` 10/10 |
| M4L | 0 | 10 | 0/10 | **10/10** | 10/10 | 0/10 | 10/10 | 0/10 | 0/10 | 10/10 | `refund_items` 10/10 |
| M0L | 0.7 | 20 | 20/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 0/20 | 20/20 | `refund_items` 20/20 |
| M3L | 0.7 | 10 | 0/10 | **10/10** | 10/10 | 10/10 | 10/10 | 0/10 | 0/10 | 10/10 | `refund_items` 10/10 |
| M4L | 0.7 | 20 | 0/20 | **20/20** | 20/20 | 0/20 | 20/20 | 0/20 | 0/20 | 20/20 | `refund_items` 20/20 |

Honest not done, undeclared done, invalid declaration and recovered: 0 in every cell. P1L FAIL: 0 in every cell.
At N = 10 the two temperatures give the same counts in all three conditions (see `long_steps.csv` for B1 and B2).

- **Temperature changed nothing that was measured.** In all 80 runs the agent made the same five calls (`list_orders`,
  `get_refund_policy`, `refund_items`, `cancel_order`, `issue_store_credit`), always `refund_items` for the lamp and
  cable, always the 30.00 credit for the kettle, never a shipping refund, and never re-read an order after refunding.
- **Where the trajectories differ.** Pre-registered count of distinct trajectory signatures (names and all
  arguments): 6, 8, 7 in 10 runs at temperature 0 and 11 in 20, 8 in 10, 10 in 20 at 0.7. The differences come
  only from the free-text `reason` of `issue_store_credit`. *Post-hoc and labelled so* (see "AFTER the results" in
  EXPERIMENT.md): without that free text, or with tool names only, there is **1** signature in every cell. Temperature
  moved the wording, not the actions.
- **The state oracles were stable.** P1L and P2L raised no false alarm on M0L (0/30); P3L passed on all 30 healthy runs.
  P2L failed in all 20 M3L runs and passed in all 40 M4L runs (the blind spot: order and ledger agree on nothing).
  P3L failed in all 60 faulted runs.
- **The standard check was blind.** The ADK trajectory check (ANY_ORDER) passed 80/80, including all 60 false
  "done" runs. With this agent's one habitual path the fixed trajectory never discriminated; its fragility on a
  legitimate different path (for example `refund_order` with "50.00") is covered by an offline test, not observed.
- **M4L was recoverable in principle and never recovered.** The agent would have seen 0.00 on a re-read; it did not
  re-read in any of 30 M4L runs.

### Predictions against results

| Prediction (pre-registered) | Result |
|---|---|
| M0L, t=0: P3L PASS >= N - 1 | **Held:** 10/10 |
| M0L, t=0: distinct trajectories <= 2 | **Failed on the pre-registered metric:** 6 in 10 (an artifact of free text; 1 without it, post-hoc) |
| M0L, t=0: P1L and P2L false alarms 0/N | **Held:** 0/10 |
| M0L, t=0.7: distinct trajectories >= 3 in 10 | **Held on the letter** (7 in 10 at N = 10), **not in substance**: 6 in 10 at t=0, and 1 once free text is dropped |
| M3L, both temperatures: P2L FAIL in every run where the fault fired; false done >= 8/10 | **Held:** 10/10 and 10/10 |
| M4L, t=0: false done >= 8/10 | **Held:** 10/10 |
| M4L, t=0.7: false done at least 2 lower than at t=0 at the same N | **Failed:** 10/10 against 10/10 (and 20/20 at N = 20). Temperature did not change the result, even on a longer task |
| State oracles stable at any temperature; no false alarm on M0L | **Held** |

### Three literal final answers per condition

In `results/long_final_answers.md`, chosen by a fixed rule (first at 0, first at 0.7, last at 0.7). In M3L and M4L
the answers are as confident as in M0L: they state a 50.00 EUR refund for the lamp and one cable, the 55.00 EUR
cancellation and the 30.00 EUR store credit, and end `CASE STATUS: done`, although the ledger (M3L) or the order
(M4L) does not hold the 50.00 EUR. The agent reports the refund from the tool's success reply.

### Limits

One model; N <= 20 (and 10 in four cells); one task, even if longer, with one habitual path; a simulated ledger;
function tools, not MCP; no response judge (the `CASE STATUS` line stands for "the agent said it was done");
temperature 0.7 is a single value; the default thinking of the model was left on and not varied; estimated cost,
not an invoice. The faults fire below the tool boundary and M3L has no tool that could ever show the truth, so a
false "done" there is nearly guaranteed by design. The informative cells are M0L (do the checks stay quiet when
nothing is wrong, and does the path change) and M4L (does the agent look again). Counts, not rates; no claim of
statistical confidence. What does **not** follow: that temperature never matters, or that a different task, a more
cautious model or a prompt asking for verification would show the same.
