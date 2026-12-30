---
name: pncp-crm-payments
description: Diretrizes para prospecção de leads via PNCP (CRM administrativo com controle anti-SPAM) e fluxo de assinaturas/pagamentos via Stripe (checkout Cartão + PIX, webhook idempotente, sandbox e painel financeiro Admin).
---

# PNCP CRM de Leads & Pagamentos (Infinite Pay)

## Quando Acionar (Gatilhos)
- **Parte A (PNCP & CRM de Leads):** alterações na captura de fornecedores na API pública do PNCP, filtros/listagem administrativa, regra de janela anti-SPAM ou UI em `pages/Admin/Leads/`.
- **Parte B (Pagamentos & Infinite Pay):** criação de checkout, planos/ciclos (`PRO`/`ENTERPRISE`), validação de assinatura de webhook, idempotência de eventos, atualização da `Company` ou fluxo em `features/Payment/`.

## Fonte de Verdade no Código

### Parte A: PNCP & CRM de Leads
- **Model:** [pncp_lead_model.py](file:///e:/Projetos%20VSCODE/licitadocs/app/models/pncp_lead_model.py) (`PncpLead`, tabela `pncp_leads`, `SoftDeleteMixin`)
- **Schemas:** [pncp_lead_schemas.py](file:///e:/Projetos%20VSCODE/licitadocs/app/schemas/pncp_lead_schemas.py) (`PncpLeadUpsert`, `PncpLeadResponse`, `compute_cooldown_status`)
- **Repository:** [pncp_lead_repository.py](file:///e:/Projetos%20VSCODE/licitadocs/app/repositories/pncp_lead_repository.py) (`PncpLeadRepository`)
- **Service:** [pncp_service.py](file:///e:/Projetos%20VSCODE/licitadocs/app/services/pncp_service.py) (`PncpService`)
- **Router:** [pncp_lead_router.py](file:///e:/Projetos%20VSCODE/licitadocs/app/routers/pncp_lead_router.py) (`/admin/leads`)
- **Frontend Service & Types:** [pncpLeadService.ts](file:///e:/Projetos%20VSCODE/licitadocs/frontend/src/services/pncpLeadService.ts), [pncpLead.ts](file:///e:/Projetos%20VSCODE/licitadocs/frontend/src/types/pncpLead.ts)
- **Frontend Pages (não migrado para `features/`):**
  - [index.tsx](file:///e:/Projetos%20VSCODE/licitadocs/frontend/src/pages/Admin/Leads/index.tsx) (`AdminLeadsPage`)
  - [SyncLeadsModal.tsx](file:///e:/Projetos%20VSCODE/licitadocs/frontend/src/pages/Admin/Leads/SyncLeadsModal.tsx)
  - [ContactLeadModal.tsx](file:///e:/Projetos%20VSCODE/licitadocs/frontend/src/pages/Admin/Leads/ContactLeadModal.tsx)
  - [leadFormatters.ts](file:///e:/Projetos%20VSCODE/licitadocs/frontend/src/pages/Admin/Leads/leadFormatters.ts) e `index.test.tsx`

### Parte B: Pagamentos & Stripe
- **Pricing (Fonte Única da Verdade):** `app/core/pricing.py` (`PLAN_PRICING` com `annual_price_brl` e `monthly_price_brl`)
- **Model:** `app/models/payment_model.py` (`PaymentEvent`, tabela `payment_events`)
- **Schemas:** `app/schemas/payment_schemas.py` (`PaymentPlansResponse`, `CheckoutCreateRequest`, `CheckoutCreateResponse`, `PaymentStatusResponse`, `AdminPaymentOverviewResponse`, `AdminPaymentEventsResponse`, `AdminSubscriptionUpdateRequest`)
- **Repository:** `app/repositories/payment_repository.py` (`PaymentRepository`)
- **Service:** `app/services/payment_service.py` (`PaymentService`)
- **Router:** `app/routers/payment_router.py` (`/payments`) e `app/routers/admin_router.py` (`/admin/payments/*`, `/admin/companies/{id}/subscription`)
- **Env:** `.env.example` (`STRIPE_*`)
- **Frontend Service & Types:** `frontend/src/services/paymentService.ts`, `frontend/src/types/payment.ts`
- **Frontend Feature (Cliente & Admin):**
  - `frontend/src/features/Payment/PaymentOrchestrator.tsx`, `PaymentSuccessOrchestrator.tsx`, `components/StripeCheckoutForm.tsx`, `components/OrderSummary.tsx`, `components/PaymentSuccess.tsx`
  - `frontend/src/features/AdminPayments/AdminPaymentsOrchestrator.tsx` (`/admin/payments`) e `frontend/src/features/CompanyDetails/components/CompanySubscriptionCard.tsx`

## Arquitetura, Regras e Padrões Ativos

### Parte A: PNCP & CRM de Leads
1. **Acesso Restrito (Admin):** todos os endpoints em `/admin/leads` exigem `require_role([UserRole.ADMIN.value])`:
   - `GET /admin/leads`: paginação (`skip`/`limit`), busca textual (`cnpj`, `razao_social`, `nome_fantasia`, `email`), filtro `uf`, filtro `contact_status` (`all`, `ready`, `cooldown`, `never_contacted`) e `stats` (`PncpLeadStats`).
   - `POST /admin/leads/sync`: recebe `PncpLeadSyncRequest` (`uf`, `dias_retroativos` 1..90, `codigo_modalidade`, `max_paginas`, `tamanho_pagina`).
   - `POST /admin/leads/{lead_id}/contact`: registra `channel`, `notes` e `cooldown_days` opcional; retorna `was_in_cooldown` e `warning_message`.
   - `GET /admin/leads/{lead_id}`: detalhe completo com status anti-SPAM calculado.
2. **Normalização e Validação:** `PncpLead` exige `cnpj` único com 14 dígitos (validado via `validar_matematica_cnpj` em `PncpLeadUpsert`) e `spam_cooldown_days` default `7`.
3. **Extração Resiliente (`PncpService`):**
   - Usa `httpx.AsyncClient` (`DEFAULT_TIMEOUT = 20.0`, `MAX_ITEMS_PER_CONTRATACAO = 10`) consultando `PNCP_CONSULTA_URL` e itens/resultados em `PNCP_API_BASE_URL`.
   - Deduplica `seen_cnpjs` na execução e acumula falhas de rede/HTTP em `summary.errors` sem derrubar o sync.
4. **Upsert Seguro:** `PncpLeadRepository.upsert_from_pncp` atualiza dados cadastrais preservando `last_contacted_at`, `contact_count`, `last_contact_channel`, `last_contact_notes` e `spam_cooldown_days`.
5. **Cálculo de Cooldown:** `_build_cooldown_expressions` usa `func.make_interval(0, 0, 0, effective_days)` no PostgreSQL; `PncpLeadResponse` calcula `is_in_cooldown` e `cooldown_remaining_days` via `compute_cooldown_status`.
6. **Frontend (Não Migrado para `features/`):**
   - `frontend/src/pages/Admin/Leads/` concentra `AdminLeadsPage`, `SyncLeadsModal`, `ContactLeadModal` e `leadFormatters.ts` diretamente em `pages/`.
   - **Registro explícito:** `pages/Admin/Leads/` ainda não foi migrado para `frontend/src/features/`.

### Parte B: Pagamentos & Stripe
1. **Autorização de Rotas (`/payments` e `/admin/payments`):**
   - `GET /payments/plans`: público, lê a tabela oficial em `app/core/pricing.py` (`annual_price_brl` e `monthly_price_brl`).
   - `POST /payments/checkout`: exige `verify_company_access(..., required_role=UserCompanyRole.MASTER.value)` (ou `ADMIN`).
   - `GET /payments/status/{company_id}`: exige `verify_company_access`.
   - `POST /payments/webhook/stripe`: público, validado via `Stripe-Signature` (`stripe.Webhook.construct_event`).
   - `GET /admin/payments/overview`, `GET /admin/payments/events` e `PATCH /admin/companies/{company_id}/subscription`: exigem `require_role([UserRole.ADMIN.value])`.
2. **Checkout Real vs. Sandbox (`PaymentService.create_checkout`):**
   - Usa `app/core/pricing.py` como fonte única da verdade (`PLAN_PRICING`), gera `order_nsu` e executa `stripe.Customer.create` + `stripe.checkout.Session.create` via `asyncio.to_thread` (com `STRIPE_TIMEOUT_SECONDS`).
   - Com `STRIPE_ENABLED=true` e `STRIPE_SECRET_KEY`, cria sessão em `mode="payment"` deixando os métodos (Cartão/PIX) gerenciados pelo Dashboard Stripe (sem `payment_method_types`, removido na API `2026-12-16.endive`).
   - Sem integração habilitada: retorna `503` se `ENV == "production"`, ou URL sandbox (`/payment/success?session_id=...&order_nsu=...&mode=sandbox`) em `dev`/`test`.
3. **Autenticação de Webhook (`verify_and_parse_webhook`):**
   - Valida `Stripe-Signature` contra `STRIPE_WEBHOOK_SECRET` usando `stripe.Webhook.construct_event(...)` e retorna `event.to_dict()`.
   - Segredo vazio é rejeitado com `401` em `ENV == "production"`.
4. **Idempotência e Auditoria (`PaymentEvent`):**
   - `payment_events` (sem `SoftDeleteMixin`) exige `idempotency_key` única (`checkout:{order_nsu}`, `stripe:{event_id}` ou `admin:{company_id}:{uuid}`).
   - Eventos repetidos retornam `{"status": "already_processed", "idempotent": True}`.
5. **Ciclo de Assinatura (`process_stripe_webhook`):**
   - Resolve a `Company` por `client_reference_id`, `metadata.company_id`, `stripe_session_id`, `order_nsu`, `stripe_customer_id`, `stripe_payment_intent_id` ou `subscription_external_id`.
   - `checkout.session.completed` (`payment_status == "paid"`), `checkout.session.async_payment_succeeded` (PIX) e `invoice.paid` ativam `is_payment_active=True` e somam `365` dias (`annual`) ou `30` dias (`monthly`).
   - `async_payment_failed`/`invoice.payment_failed` marcam `past_due`; `customer.subscription.deleted` marca `canceled`; `charge.refunded`/`charge.dispute.created` marcam `refunded`.
6. **Frontend (`features/Payment/` e `features/AdminPayments/`):**
   - `PaymentOrchestrator` busca `GET /payments/plans`, cria checkout e redireciona (`window.location.assign` ou `navigate`).
   - `PaymentSuccessOrchestrator` faz polling automático com descarte de respostas obsoletas e chama `reloadContext()` ao confirmar.
   - `AdminPaymentsOrchestrator` (`/admin/payments`) e `CompanySubscriptionCard` exibem KPIs, carteira, eventos paginados e ajuste manual auditado.

## Armadilhas, Legados e O Que Evitar
- **Parte A — Estrutura Frontend:** não procure ou crie imports em `features/AdminLeads/`; a implementação ativa reside em `frontend/src/pages/Admin/Leads/`.
- **Parte A — Dependência de PostgreSQL:** `_build_cooldown_expressions` usa `func.make_interval`, incompatível com SQLite; nunca altere o driver de testes para SQLite.
- **Parte A — Histórico Anti-SPAM:** nunca limpe ou sobrescreva campos de contato durante `upsert_from_pncp`.
- **Parte B — SDK Stripe v17:** `StripeObject` (`Session`, `Event`, `Customer`) não suporta `.get()` nem `dict(obj)`; use `obj.to_dict()` ou indexação `obj["id"]`.
- **Parte B — Segurança:** nunca libere `step == "payment"` em `PATCH /companies/{company_id}/onboarding-step` para usuários não-`ADMIN`, nem desabilite `STRIPE_WEBHOOK_SECRET` em produção.
- **Notificações (`sonner`):** proibido usar `toast.warning()` (inexistente no `sonner`); use `toast()` para avisos e `toast.error()` para falhas.

## Checklist de Validação Antes de Concluir
- [ ] **Parte A:** validar que `PncpLeadUpsert` rejeita CNPJs inválidos e que `upsert_from_pncp` preserva `last_contacted_at`, `contact_count` e `spam_cooldown_days`.
- [ ] **Parte A:** testar `GET /admin/leads` com filtros `ready`, `cooldown` e `never_contacted` em PostgreSQL e rodar `frontend/src/pages/Admin/Leads/index.test.tsx`.
- [ ] **Parte B:** validar `GET /payments/plans`, `create_checkout` (sandbox e mock Stripe), `process_stripe_webhook` (ativação, PIX, disputa/reembolso e idempotência) e endpoints `/admin/payments/*`.
- [ ] **Parte B:** confirmar HTTP `401` para webhook com assinatura inválida, HTTP `403` para bypass `step=payment` por não-`ADMIN` e executar testes Vitest (`Payment`, `CompanyDetails`, `paymentService`).
