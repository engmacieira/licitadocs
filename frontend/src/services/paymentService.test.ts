import { describe, it, expect, vi, beforeEach } from 'vitest';
import { paymentService } from './paymentService';
import api from './api';
import type { CheckoutCreatePayload, CheckoutResponse, PaymentStatusResponse } from '../types';

vi.mock('./api', () => ({
    default: {
        post: vi.fn(),
        get: vi.fn(),
        patch: vi.fn(),
    },
}));

describe('paymentService', () => {
    beforeEach(() => {
        vi.clearAllMocks();
    });

    it('getPlans should call api.get with /payments/plans', async () => {
        const mockPlans = { default_plan: 'PRO', plans: [], payment_methods: ['card', 'pix'] };
        vi.mocked(api.get).mockResolvedValueOnce({ data: mockPlans });

        const result = await paymentService.getPlans();

        expect(api.get).toHaveBeenCalledWith('/payments/plans');
        expect(result).toEqual(mockPlans);
    });

    it('createCheckout should call api.post with /payments/checkout and return response data', async () => {
        const payload: CheckoutCreatePayload = {
            company_id: 'comp-123',
            plan: 'PRO',
            billing_cycle: 'annual',
        };
        const mockResponse: CheckoutResponse = {
            checkout_url: 'https://checkout.stripe.com/c/pay/cs_test_abc',
            session_id: 'cs_test_abc',
            order_nsu: 'licita-comp-123-xyz',
            status: 'pending',
            mode: 'stripe',
            amount_cents: 17880,
            currency: 'brl',
        };
        vi.mocked(api.post).mockResolvedValueOnce({ data: mockResponse });

        const result = await paymentService.createCheckout(payload);

        expect(api.post).toHaveBeenCalledWith('/payments/checkout', payload);
        expect(result).toEqual(mockResponse);
    });

    it('getStatus should call api.get with /payments/status/:companyId and return status', async () => {
        const mockStatus: PaymentStatusResponse = {
            company_id: 'comp-123',
            is_payment_active: true,
            subscription_status: 'active',
            subscription_plan: 'PRO',
            subscription_billing_cycle: 'annual',
            subscription_current_period_end: '2027-11-20T00:00:00Z',
            last_payment_at: '2026-11-20T22:00:00Z',
        };
        vi.mocked(api.get).mockResolvedValueOnce({ data: mockStatus });

        const result = await paymentService.getStatus('comp-123');

        expect(api.get).toHaveBeenCalledWith('/payments/status/comp-123');
        expect(result).toEqual(mockStatus);
    });

    it('adminUpdateSubscription should call api.patch with /admin/companies/:id/subscription', async () => {
        const mockStatus: PaymentStatusResponse = {
            company_id: 'comp-123',
            is_payment_active: true,
            subscription_status: 'active',
        };
        vi.mocked(api.patch).mockResolvedValueOnce({ data: mockStatus });

        const result = await paymentService.adminUpdateSubscription('comp-123', {
            is_payment_active: true,
            subscription_status: 'active',
            reason: 'Cortesia',
        });

        expect(api.patch).toHaveBeenCalledWith('/admin/companies/comp-123/subscription', {
            is_payment_active: true,
            subscription_status: 'active',
            reason: 'Cortesia',
        });
        expect(result).toEqual(mockStatus);
    });
});
