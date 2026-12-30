import api from './api';
import type {
    AdminPaymentEventsResponse,
    AdminPaymentOverview,
    AdminSubscriptionUpdatePayload,
    CheckoutCreatePayload,
    CheckoutResponse,
    PaymentPlansResponse,
    PaymentStatusResponse,
} from '../types';

export interface AdminPaymentEventsFilters {
    skip?: number;
    limit?: number;
    company_id?: string;
    status?: string;
    event_type?: string;
    provider?: string;
}

/**
 * Serviço responsável pela integração de pagamentos (Stripe),
 * consulta de planos/assinaturas e acompanhamento administrativo financeiro.
 */
export const paymentService = {
    /**
     * Busca a tabela oficial de preços e métodos de pagamento no backend.
     */
    getPlans: async (): Promise<PaymentPlansResponse> => {
        const { data } = await api.get<PaymentPlansResponse>('/payments/plans');
        return data;
    },

    /**
     * Cria uma sessão de checkout Stripe para ativação ou renovação de assinatura.
     */
    createCheckout: async (payload: CheckoutCreatePayload): Promise<CheckoutResponse> => {
        const { data } = await api.post<CheckoutResponse>('/payments/checkout', payload);
        return data;
    },

    /**
     * Consulta o estado atual de pagamento e assinatura de uma empresa.
     */
    getStatus: async (companyId: string): Promise<PaymentStatusResponse> => {
        const { data } = await api.get<PaymentStatusResponse>(`/payments/status/${companyId}`);
        return data;
    },

    /**
     * [Admin] Retorna KPIs financeiros consolidados de assinaturas.
     */
    getAdminOverview: async (): Promise<AdminPaymentOverview> => {
        const { data } = await api.get<AdminPaymentOverview>('/admin/payments/overview');
        return data;
    },

    /**
     * [Admin] Lista eventos de pagamento, webhooks Stripe e ajustes manuais.
     */
    getAdminEvents: async (
        filters: AdminPaymentEventsFilters = {},
    ): Promise<AdminPaymentEventsResponse> => {
        const cleanParams = Object.fromEntries(
            Object.entries(filters).filter(([, value]) => value !== undefined && value !== ''),
        );
        const { data } = await api.get<AdminPaymentEventsResponse>('/admin/payments/events', {
            params: cleanParams,
        });
        return data;
    },

    /**
     * [Admin] Atualiza manualmente a assinatura de uma empresa (cortesia/suporte/revogação).
     */
    adminUpdateSubscription: async (
        companyId: string,
        payload: AdminSubscriptionUpdatePayload,
    ): Promise<PaymentStatusResponse> => {
        const { data } = await api.patch<PaymentStatusResponse>(
            `/admin/companies/${companyId}/subscription`,
            payload,
        );
        return data;
    },
};
