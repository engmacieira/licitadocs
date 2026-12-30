import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { PaymentSuccess } from './PaymentSuccess';

describe('PaymentSuccess Component', () => {
    const defaultProps = {
        legalName: 'Empresa Teste LTDA',
    };

    it('should render the success message "Tudo Pronto!"', () => {
        render(<PaymentSuccess {...defaultProps} />);
        expect(screen.getByText('Tudo Pronto!')).toBeInTheDocument();
    });

    it('should display the legal name of the company and activation notice', () => {
        render(<PaymentSuccess {...defaultProps} />);
        expect(screen.getByText(defaultProps.legalName)).toBeInTheDocument();
        expect(screen.getByText(/O pagamento foi confirmado e a conta da empresa/i)).toBeInTheDocument();
        expect(screen.getByText(/Assinatura ativada com sucesso/i)).toBeInTheDocument();
    });

    it('should call onGoToDashboard and render receipt link when provided', () => {
        const onGo = vi.fn();
        render(
            <PaymentSuccess
                {...defaultProps}
                receiptUrl="https://pay.stripe.com/receipts/test"
                onGoToDashboard={onGo}
            />,
        );

        fireEvent.click(screen.getByRole('button', { name: /Ir para o Dashboard/i }));
        expect(onGo).toHaveBeenCalledTimes(1);

        const link = screen.getByRole('link', { name: /Ver Comprovante/i });
        expect(link).toHaveAttribute('href', 'https://pay.stripe.com/receipts/test');
    });

    it('should block arbitrary, non-HTTPS, or non-Stripe receipt URLs (Open Redirect protection)', () => {
        const maliciousUrls = [
            'https://evil.example/phishing',
            'http://pay.stripe.com/receipts/insecure',
            'javascript:alert(1)',
            'https://pay.stripe.com.evil.example/receipts/test',
        ];

        for (const badUrl of maliciousUrls) {
            const { unmount } = render(
                <PaymentSuccess {...defaultProps} receiptUrl={badUrl} />,
            );
            expect(screen.queryByRole('link', { name: /Ver Comprovante/i })).not.toBeInTheDocument();
            unmount();
        }
    });
});
