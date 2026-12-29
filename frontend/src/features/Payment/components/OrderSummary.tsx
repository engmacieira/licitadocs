import { APP_CONFIG, PRICING_CONFIG } from '../../../config/app.config';
import type { PlanPricing } from '../../../types';
import { Wallet, CheckCircle2 } from 'lucide-react';

interface OrderSummaryProps {
    plan?: PlanPricing | null;
}

function formatBRL(value: number): string {
    return value.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/**
 * Componente visual que exibe o resumo real do pedido no checkout.
 * Consome os valores oficiais vindos do backend (GET /payments/plans),
 * exibindo o valor anual (pagamento único) e o equivalente mensal (12x).
 */
export function OrderSummary({ plan }: OrderSummaryProps) {
    const annualPrice = plan?.annual_price_brl ?? PRICING_CONFIG.plans.PRO.annualPrice;
    const monthlyEquivalent = plan?.monthly_price_brl ?? PRICING_CONFIG.plans.PRO.monthlyEquivalent;
    const planTitle = plan?.name || `${APP_CONFIG.name} PRO`;
    const planDescription = plan?.description || 'Assinatura Anual — Acesso completo por 12 meses.';

    return (
        <div className="bg-slate-900 p-8 text-white md:w-2/5 flex flex-col justify-between relative overflow-hidden">
            {/* Background Decorativo com Efeito Glow */}
            <div className="absolute top-0 right-0 -mr-16 -mt-16 w-64 h-64 bg-blue-600 rounded-full opacity-20 blur-3xl"></div>
            <div className="absolute bottom-0 left-0 -ml-16 -mb-16 w-64 h-64 bg-purple-600 rounded-full opacity-20 blur-3xl"></div>

            <div className="relative z-10">
                <h3 className="text-lg font-medium text-slate-300 mb-6 flex items-center gap-2">
                    <Wallet className="h-5 w-5" /> Resumo do Pedido
                </h3>

                <div className="space-y-4">
                    <div className="flex justify-between items-start pb-4 border-b border-slate-700 gap-4">
                        <div>
                            <h4 className="font-bold text-lg">{planTitle}</h4>
                            <p className="text-sm text-slate-400">Assinatura Anual</p>
                        </div>
                        <span className="font-semibold whitespace-nowrap">
                            R$ {formatBRL(annualPrice)}
                        </span>
                    </div>

                    <p className="text-xs text-slate-300 leading-relaxed">
                        {planDescription}
                    </p>

                    <div className="space-y-2 pt-2 text-sm">
                        <div className="flex justify-between text-slate-300">
                            <span>Pagamento único anual</span>
                            <span>R$ {formatBRL(annualPrice)}</span>
                        </div>
                        <div className="flex justify-between text-blue-300 font-medium">
                            <span>Equivalente mensal (12x)</span>
                            <span>R$ {formatBRL(monthlyEquivalent)}/mês</span>
                        </div>
                    </div>

                    <div className="pt-3 space-y-2 text-xs text-slate-300">
                        <div className="flex items-center gap-2">
                            <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                            <span>Liberação automática após confirmação</span>
                        </div>
                        <div className="flex items-center gap-2">
                            <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                            <span>Aceita Cartão de Crédito e PIX</span>
                        </div>
                    </div>
                </div>
            </div>

            <div className="relative z-10 mt-8 pt-6 border-t border-slate-700">
                <div className="flex justify-between items-end">
                    <div>
                        <span className="text-slate-400 text-sm block">Total a pagar hoje</span>
                        <span className="text-xs text-slate-400">
                            ou 12x de R$ {formatBRL(monthlyEquivalent)}
                        </span>
                    </div>
                    <span className="text-3xl font-bold text-white whitespace-nowrap">
                        R$ {formatBRL(annualPrice)}
                    </span>
                </div>
                <p className="text-xs text-slate-400 mt-2">
                    Cobrança anual com vigência de 12 meses a partir da confirmação.
                </p>
            </div>
        </div>
    );
}
