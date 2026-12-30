import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { OrderSummary } from './OrderSummary';
import { APP_CONFIG, PRICING_CONFIG } from '../../../config/app.config';

describe('OrderSummary Component', () => {
    it('should render the order summary title', () => {
        render(<OrderSummary />);
        expect(screen.getByText('Resumo do Pedido')).toBeInTheDocument();
    });

    it('should render fallback annual and monthly equivalent prices without fake R$ 0,00 discount', () => {
        render(<OrderSummary />);

        const annualStr = `R$ ${PRICING_CONFIG.plans.PRO.annualPrice.toLocaleString('pt-BR', { minimumFractionDigits: 2 })}`;
        const monthlyStr = `R$ ${PRICING_CONFIG.plans.PRO.monthlyEquivalent.toLocaleString('pt-BR', { minimumFractionDigits: 2 })}/mês`;

        expect(screen.getByText(`${APP_CONFIG.name} PRO`)).toBeInTheDocument();
        expect(screen.getByText('Assinatura Anual')).toBeInTheDocument();
        expect(screen.getAllByText(annualStr).length).toBeGreaterThanOrEqual(2);
        expect(screen.getByText(monthlyStr)).toBeInTheDocument();
        expect(screen.queryByText('R$ 0,00')).not.toBeInTheDocument();
    });

    it('should render dynamic prices received from backend plan prop', () => {
        render(
            <OrderSummary
                plan={{
                    code: 'PRO',
                    name: 'LicitaDocs PRO Custom',
                    description: 'Plano anual completo',
                    annual_price_brl: 360.0,
                    monthly_price_brl: 30.0,
                    annual_price_cents: 36000,
                    monthly_price_cents: 3000,
                    billing_period_days: 365,
                    currency: 'brl',
                }}
            />,
        );

        expect(screen.getByText('LicitaDocs PRO Custom')).toBeInTheDocument();
        expect(screen.getAllByText('R$ 360,00').length).toBeGreaterThanOrEqual(2);
        expect(screen.getByText('R$ 30,00/mês')).toBeInTheDocument();
    });
});
