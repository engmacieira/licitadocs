import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { PaymentPage } from './index';
import { paymentService } from '../../services/paymentService';

const mockNavigate = vi.fn();
vi.mock('react-router-dom', async (importOriginal) => {
    const actual = await importOriginal<typeof import('react-router-dom')>();
    return {
        ...actual,
        useLocation: vi.fn().mockReturnValue({ pathname: '/payment', state: {}, search: '' }),
        useNavigate: () => mockNavigate,
        useSearchParams: () => [new URLSearchParams(), vi.fn()],
    };
});

vi.mock('../../contexts/AuthContext', () => ({
    useAuth: () => ({
        currentCompany: { id: '1', razao_social: 'Empresa Teste' },
        loading: false,
    }),
}));

vi.mock('../../services/paymentService', () => ({
    paymentService: {
        getPlans: vi.fn().mockResolvedValue({
            default_plan: 'PRO',
            payment_methods: ['card', 'pix'],
            plans: [],
        }),
        createCheckout: vi.fn(),
        getStatus: vi.fn(),
    },
}));

describe('PaymentPage Integration Test', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        vi.mocked(paymentService.getPlans).mockResolvedValue({
            default_plan: 'PRO',
            payment_methods: ['card', 'pix'],
            plans: [],
        });
    });

    it('deve renderizar a área de checkout e o formulário Stripe', () => {
        render(<PaymentPage />);

        expect(screen.getByText('Pagamento Seguro')).toBeInTheDocument();
        expect(screen.getByText(/Redirecionamento Seguro para Stripe/i)).toBeInTheDocument();
        expect(screen.getByRole('button', { name: /Pagar com Stripe/i })).toBeInTheDocument();
    });

    it('deve iniciar o checkout e redirecionar para a rota sandbox ao clicar no botão', async () => {
        vi.mocked(paymentService.createCheckout).mockResolvedValueOnce({
            checkout_url: '/payment/success?session_id=cs_sandbox_1&order_nsu=licita-1&mode=sandbox',
            session_id: 'cs_sandbox_1',
            order_nsu: 'licita-1',
            status: 'pending',
            mode: 'sandbox',
            amount_cents: 17880,
            currency: 'brl',
        });

        const user = userEvent.setup();
        render(<PaymentPage />);

        const payButton = screen.getByRole('button', { name: /Pagar com Stripe/i });
        await user.click(payButton);

        await waitFor(() => {
            expect(paymentService.createCheckout).toHaveBeenCalledWith({
                company_id: '1',
                plan: 'PRO',
                billing_cycle: 'annual',
            });
            expect(mockNavigate).toHaveBeenCalledWith(
                '/payment/success?session_id=cs_sandbox_1&order_nsu=licita-1&mode=sandbox',
            );
        });
    });
});
