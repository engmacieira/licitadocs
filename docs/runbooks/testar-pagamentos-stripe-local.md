# 🧪 Runbook: Testar Pagamentos Stripe Localmente (3 Terminais)

Guia rápido para rodar o fluxo completo de pagamentos (**Checkout Stripe → Cartão/PIX de teste → Webhook local → Confirmação automática → Painel Admin**) em ambiente de desenvolvimento (`dev` / Neon).

---

## Pré-requisitos
* **Doppler CLI** autenticado no projeto `licitadocs` (config `dev` com `STRIPE_ENABLED=true`, `STRIPE_SECRET_KEY=sk_test_...` ou `rk_test_...`, `STRIPE_WEBHOOK_SECRET=whsec_...`).
* **Stripe CLI** instalada e autenticada (`stripe login` → `stripe login --complete-device`).
* **Migration aplicada no banco `dev`:**
  ```powershell
  doppler run -- uv run alembic upgrade head
  ```

---

## Os 3 Terminais

Abra **3 terminais PowerShell** na raiz do repositório (`C:\projetos\licitadocs`) e execute um comando em cada:

### Terminal 1 — Backend (FastAPI)
```powershell
doppler run -- uv run uvicorn app.main:app --reload --port 8000
```
* Sobe a API em `http://127.0.0.1:8000` usando as variáveis do **Doppler (`dev`)** e o banco **Neon**.

### Terminal 2 — Frontend (React / Vite)
```powershell
cd frontend
doppler run -- npm run dev
```
* Sobe o frontend em `http://localhost:5173` injetando automaticamente as variáveis `VITE_*` do **Doppler (`dev`)**.

### Terminal 3 — Stripe CLI (Webhook Listener)
```powershell
stripe listen --events checkout.session.completed,checkout.session.async_payment_succeeded,checkout.session.async_payment_failed,checkout.session.expired,charge.refunded --forward-to http://127.0.0.1:8000/payments/webhook/stripe
```
* Fica escutando os eventos da sua conta **Stripe Sandbox/Teste** e encaminha cada webhook para o seu FastAPI local.
* Quando aparecer `Ready! You are using Stripe API Version...`, o túnel está ativo.

> **Dica:** Se o PowerShell disser que `stripe` não é reconhecido, abra um terminal novo ou atualize o `PATH` na sessão atual:
> ```powershell
> $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
> ```

---

## Passo a Passo do Teste na Tela

1. Faça login em `http://localhost:5173/login` com um usuário **`MASTER`** da empresa.
2. Acesse `http://localhost:5173/payment` e confira o resumo do pedido (os valores vêm diretamente de `app/core/pricing.py` via `GET /payments/plans`).
3. Clique em **"Pagar com Stripe"** — você será redirecionado para o **Stripe Checkout (Modo Teste)**.
4. Pague usando os dados de teste da Stripe:
   * **Cartão de Crédito (aprovado):** `4242 4242 4242 4242` | qualquer validade futura (ex.: `12/30`) | qualquer CVC (`123`).
   * **PIX:** selecione a opção PIX na tela de teste da Stripe (quando habilitada no sandbox) e simule a confirmação.
5. A Stripe redireciona de volta para `http://localhost:5173/payment/success?session_id=...`:
   * No **Terminal 3**, você verá `checkout.session.completed` ser entregue com status `200`.
   * A tela `/payment/success` faz polling automático e muda para **"Tudo Pronto!"**.
6. Para acompanhar como Administrador, acesse `http://localhost:5173/admin/payments` (*Financeiro & Assinaturas*) ou abra os detalhes da empresa em `/admin/companies/<id>`.

---

## Utilitários e Problemas Comuns

* **Ver o `whsec_...` da sua Stripe CLI local:**
  ```powershell
  stripe listen --print-secret
  ```
  *(O valor exibido deve ser exatamente o mesmo salvo em `STRIPE_WEBHOOK_SECRET` no Doppler `dev`.)*
* **Validar todas as variáveis do ambiente `dev`:**
  ```powershell
  doppler run -c dev -- uv run python tools/smoke_env.py --scope backend
  ```
* **Onde alterar os valores do plano anual / equivalente mensal:**
  Edite `annual_price_brl` e `monthly_price_brl` em `app/core/pricing.py`.
* **`POST /payments/checkout` retornando `401 Unauthorized`:**
  O token JWT da sessão expirou (padrão: 30 min). Refaça o login em `/login`.
* **Webhook retornando `401` no Terminal 3:**
  Confira se o `STRIPE_WEBHOOK_SECRET` no Doppler `dev` bate com o retorno de `stripe listen --print-secret` e reinicie o **Terminal 1**.
