# ADR 0003 — Migração de Pagamentos da Infinite Pay para Stripe

- **Status:** Aceito
- **Data:** 2026-12-29

## Contexto
A integração inicial de pagamentos utilizava Infinite Pay com valores divergentes entre o frontend (`R$ 178,80` com desconto hardcoded para `R$ 0,00`) e o backend (`R$ 1.990,00`), sem migration Alembic para `payment_events`/`subscription_*`, sem polling na tela de retorno e sem acompanhamento financeiro no painel administrativo.

## Decisão
1. **Migrar o gateway para o Stripe** usando a SDK oficial (`stripe` via `uv`) com `Stripe Checkout` em `mode="payment"` e `payment_method_types=["card", "pix"]` para a assinatura anual (pagamento único com vigência de 365 dias).
2. **Centralizar os preços em `app/core/pricing.py`** (`annual_price_brl` e `monthly_price_brl`) e expor `GET /payments/plans` como fonte única da verdade para o frontend.
3. **Webhooks oficiais e idempotentes:** substituir `/payments/webhook/infinitepay` por `/payments/webhook/stripe`, validando `Stripe-Signature` via `stripe.Webhook.construct_event` e persistindo eventos em `payment_events` (regularizado via Alembic `e7a1c3f9b2d4`).
4. **Hardening de segurança:** bloquear `PATCH /companies/{company_id}/onboarding-step?step=payment` para usuários não-`ADMIN`.
5. **Backoffice Financeiro:** criar endpoints `/admin/payments/overview`, `/admin/payments/events` e `PATCH /admin/companies/{company_id}/subscription`, além da página `/admin/payments`, coluna dedicada em `CompaniesTable` e card `CompanySubscriptionCard` em `CompanyDetails`.

## Consequências
- **Positivas:** Elimina divergência de cobrança, suporta Cartão + PIX no mesmo checkout, garante auditoria completa de webhooks e dá visibilidade financeira total ao Admin.
- **Operacionais:** Requer configuração de `STRIPE_ENABLED`, `STRIPE_SECRET_KEY` e `STRIPE_WEBHOOK_SECRET` no Doppler (`dev` com chaves Test e `prd` com chaves Live) e cadastro do endpoint `POST /payments/webhook/stripe` no Stripe Dashboard.
