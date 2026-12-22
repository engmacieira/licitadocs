# 🧠 Domínio e Regras de Negócio — LicitaDocs

Este documento consolida as entidades centrais, regras de conformidade, modelo multi-tenant e histórias de usuário ativas do **LicitaDocs**.

---

## 1. Proposta de Valor e Personas

O **LicitaDocs** opera no modelo **Compliance-as-a-Service (Concierge)** para empresas participantes de licitações públicas no Brasil: a equipe operacional e os fluxos automatizados mantêm as certidões válidas no Cofre Digital para que o cliente apenas acompanhe a regularidade e baixe o Kit Licitação atualizado.

* **Cliente (Empresa Licitante):** Realiza onboarding (cadastro, pagamento e assinatura da procuração), acompanha o semáforo de conformidade, baixa o Kit Licitação em `.zip`, gera declarações personalizadas e utiliza o Consultor IA para dúvidas sobre seus documentos.
* **Operação / Admin (`ADMIN`):** Monitora vencimentos, gerencia catálogo de documentos e regras de emissão, executa uploads/renovações para clientes, atende tickets no Inbox bilateral e prospecta novas empresas via CRM PNCP.

---

## 2. Entidades Centrais

| Entidade | Papel no Domínio | Regras Críticas |
| :--- | :--- | :--- |
| **`User`** | Usuário autenticado | Papéis globais (`UserRole`): `ADMIN` (staff interno) e `CLIENT`. Validação matemática de CPF e verificação de e-mail (`is_email_verified`). |
| **`Company`** | Tenant (PJ licitante) | CNPJ único validado matematicamente. Só é considerada **REGULAR** quando cumpre: aceite de termos + pagamento ativo + procuração assinada + verificação admin + e-mail do responsável verificado. |
| **`UserCompanyLink`** | Vínculo N:N Usuário ↔ Empresa | Papéis locais (`UserCompanyRole`): `MASTER` (gestor completo da conta) e `VIEWER` (somente leitura/download). |
| **`Document`** | Artefato físico (PDF) | Armazena `file_path` no storage privado, metadados de upload e origem (`is_client_upload` vs emissão operacional/automática). Suporta versionamento e *Soft Delete*. |
| **`Certificate`** | Inteligência documental (1:1 com `Document`) | Datas de emissão/validade, código de autenticidade e status de conformidade. |
| **`EmissionRule` / `EmissionRequest`** | Diretório e fila de emissão | Regras de emissão por abrangência (Nacional, Estadual, Municipal) e fila de solicitações assistidas/automatizadas. |
| **`PncpLead`** | Prospecção comercial (independente de `Company`) | Fornecedores capturados da API do PNCP com deduplicação por CNPJ e controle anti-SPAM (`spam_cooldown_days`, padrão 7 dias). |
| **`PaymentEvent`** | Histórico de assinatura | Eventos de checkout e webhooks idempotentes da Infinite Pay que ativam/atualizam `is_payment_active`. |

---

## 3. Segurança, Multi-Tenancy e RBAC

1. **Isolamento Estrito por Tenant:** Toda leitura ou escrita de dados empresariais (`Document`, `Certificate`, `Company`, `Message`, `AIUsage`) é obrigatoriamente filtrada por `user_company_links`.
2. **Proteção Anti-IDOR / BOLA:** Rotas de visualização e download validam se o `company_id` do recurso pertence às empresas vinculadas ao usuário autenticado.
3. **Privilégio Administrativo:** Apenas usuários com papel global `ADMIN` acessam rotas `/admin/*` e podem operar em nome de múltiplos tenants para suporte e auditoria.
4. **Trilha de Auditoria:** Operações críticas são registradas via `AuditMiddleware` e `AuditLog`.

---

## 4. Fluxos Críticos de Negócio

### Funil de Onboarding (Semáforo de Regularidade)
1. **Aceite de Termos:** Consentimento legal (`TermsOfUse` / `PrivacyPolicy`).
2. **Pagamento Ativo:** Confirmação via checkout/webhook **Infinite Pay**.
3. **Dados Cadastrais:** Perfil completo da PJ e verificação de e-mail.
4. **Procuração Digital:** Assinatura do documento autorizando a LicitaDocs a representar a empresa junto aos órgãos públicos.
5. **Verificação Admin:** Revisão final pela equipe interna liberando operação plena.

### Ciclo de Vida do Cofre Digital
* `PENDING`: Aguardando validação administrativa.
* `VALID`: Documento verificado dentro do prazo de validade.
* `WARNING`: Próximo ao vencimento (elegível para alertas via E-mail/WhatsApp).
* `EXPIRED`: Vencido (impacta regularidade da empresa).
* `ERROR`: Falha técnica na extração ou validação.

### Restrições do Consultor IA (AI Concierge)
* Opera em modo **RAG restrito** exclusivamente sobre os documentos do tenant autenticado (não analisa editais externos arbitrários).
* Possui proteção contra *prompt injection* (`<user_input>`, `max_length=1000`, rate limiting) e cota diária de tokens por empresa (`DAILY_TOKEN_LIMIT = 30000`).

---

## 5. Histórias de Usuário Ativas (Core)

* **`US-01` — Adesão e Procuração Digital:** Como novo cliente, quero criar minha conta, contratar meu plano (Infinite Pay) e assinar digitalmente a procuração para que a LicitaDocs tenha poderes para obter minhas certidões.
* **`US-02` — Dashboard de Conformidade:** Como cliente, quero ver imediatamente via semáforo visual se minha empresa está apta para licitar.
* **`US-03` — Download do Kit Licitação:** Como cliente, quero baixar um `.zip` em streaming contendo todas as certidões válidas organizadas por categoria.
* **`US-04` — Consultor IA (Tira-Dúvidas):** Como cliente, quero tirar dúvidas sobre o teor e a validade das minhas certidões diretamente na plataforma, respeitando a cota diária.
* **`US-05` — Radar de Vencimentos e Alertas:** Como admin, quero monitorar certidões próximas do vencimento e disparar alertas multicanal (E-mail e WhatsApp) antes que vençam.
* **`US-06` — Emissão Assistida e Automatizada:** Como operação/sistema, quero gerenciar regras de emissão e crawlers (Cartão CNPJ, TST, FGTS) para manter o cofre sempre atualizado.
* **`US-07` — Prospecção PNCP com Anti-SPAM:** Como admin, quero sincronizar fornecedores do PNCP por UF/modalidade e registrar abordagens respeitando a janela de cooldown para conformidade e boas práticas comerciais.
