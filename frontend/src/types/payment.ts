/** Definição oficial de preço e ciclo de um plano retornada pela API. */
export interface PlanPricing {
    code: string;
    name: string;
    description: string;
    annual_price_brl: number;
    monthly_price_brl: number;
    annual_price_cents: number;
    monthly_price_cents: number;
    billing_period_days: number;
    currency: string;
}

/** Catálogo oficial de planos e métodos aceitos no Stripe Checkout. */
export interface PaymentPlansResponse {
    default_plan: string;
    plans: PlanPricing[];
    payment_methods: string[];
}

/** Payload para criação de sessão de checkout no gateway Stripe. */
export interface CheckoutCreatePayload {
    company_id: string;
    plan?: string;
    billing_cycle?: string;
}

/** Resposta retornada pela API ao criar uma sessão de checkout. */
export interface CheckoutResponse {
    checkout_url: string;
    session_id: string;
    order_nsu: string;
    status: string;
    mode: 'stripe' | 'sandbox' | string;
    amount_cents: number;
    currency: string;
}

/** Estado atual do pagamento e da assinatura de uma empresa. */
export interface PaymentStatusResponse {
    company_id: string;
    is_payment_active: boolean;
    subscription_status: string;
    subscription_plan?: string | null;
    subscription_billing_cycle?: string | null;
    subscription_current_period_end?: string | null;
    last_payment_at?: string | null;
    stripe_customer_id?: string | null;
    latest_receipt_url?: string | null;
}

/** KPIs financeiros consolidados para o Painel Administrativo. */
export interface AdminPaymentOverview {
    total_companies: number;
    active_subscriptions: number;
    pending_subscriptions: number;
    past_due_subscriptions: number;
    canceled_subscriptions: number;
    refunded_subscriptions: number;
    estimated_annual_revenue_cents: number;
    estimated_mrr_cents: number;
    confirmed_revenue_month_cents: number;
}

/** Evento de pagamento/webhook retornado na listagem administrativa. */
export interface AdminPaymentEvent {
    id: string;
    company_id?: string | null;
    company_name?: string | null;
    company_cnpj?: string | null;
    provider: string;
    event_type: string;
    status: string;
    currency: string;
    amount_cents?: number | null;
    order_nsu?: string | null;
    stripe_event_id?: string | null;
    stripe_session_id?: string | null;
    receipt_url?: string | null;
    processed_at?: string | null;
    created_at?: string | null;
}

/** Resposta paginada de eventos de pagamento no Backoffice. */
export interface AdminPaymentEventsResponse {
    items: AdminPaymentEvent[];
    total: number;
    skip: number;
    limit: number;
}

/** Payload para ajuste/cortesia manual de assinatura pelo Administrador. */
export interface AdminSubscriptionUpdatePayload {
    is_payment_active: boolean;
    subscription_status: 'active' | 'pending' | 'past_due' | 'canceled' | 'expired' | 'refunded';
    subscription_plan?: string;
    period_days?: number;
    reason: string;
}
