import { useState } from 'react';
import { CreditCard, CheckCircle2, Clock, AlertTriangle, ShieldAlert } from 'lucide-react';
import { toast } from 'sonner';

import { Button } from '../../../components/ui/Button';
import { paymentService } from '../../../services/paymentService';
import type { AdminPaymentEvent, Company, PaymentStatusResponse } from '../../../types';

interface CompanySubscriptionCardProps {
    company: Company;
    events: AdminPaymentEvent[];
    onSubscriptionUpdated: (updated: PaymentStatusResponse) => void;
}

function formatDate(value?: string | null): string {
    if (!value) return '—';
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return '—';
    return d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric' });
}

function formatCents(cents?: number | null): string {
    if (cents == null) return '—';
    return (cents / 100).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

/**
 * Card administrativo de Assinatura & Pagamentos exibido nos Detalhes da Empresa.
 * Mostra status Stripe, vigência, histórico recente de eventos e ajuste manual auditado.
 */
export function CompanySubscriptionCard({
    company,
    events,
    onSubscriptionUpdated,
}: CompanySubscriptionCardProps) {
    const [showOverride, setShowOverride] = useState(false);
    const [reason, setReason] = useState('');
    const [periodDays, setPeriodDays] = useState(365);
    const [saving, setSaving] = useState(false);

    const isActive = Boolean(company.is_payment_active);
    const statusLabel = (company.subscription_status || (isActive ? 'active' : 'pending')).toLowerCase();

    const handleManualAction = async (activate: boolean) => {
        if (reason.trim().length < 3) {
            toast.error('Informe um motivo com pelo menos 3 caracteres para a auditoria.');
            return;
        }
        setSaving(true);
        try {
            const updated = await paymentService.adminUpdateSubscription(company.id, {
                is_payment_active: activate,
                subscription_status: activate ? 'active' : 'canceled',
                subscription_plan: company.subscription_plan || 'PRO',
                period_days: activate ? periodDays : 0,
                reason: reason.trim(),
            });
            onSubscriptionUpdated(updated);
            setReason('');
            setShowOverride(false);
            toast.success(
                activate ? 'Assinatura ativada manualmente!' : 'Assinatura revogada manualmente.',
            );
        } catch (error) {
            console.error(error);
            toast.error('Não foi possível atualizar a assinatura.');
        } finally {
            setSaving(false);
        }
    };

    return (
        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm space-y-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 pb-4">
                <div className="flex items-center gap-2">
                    <CreditCard className="h-5 w-5 text-purple-600" />
                    <h3 className="font-bold text-slate-900">Assinatura &amp; Pagamentos (Stripe)</h3>
                </div>
                <div className="flex items-center gap-3">
                    {isActive ? (
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 border border-emerald-200">
                            <CheckCircle2 className="h-3.5 w-3.5" /> Pagamento Ativo
                        </span>
                    ) : statusLabel === 'past_due' ? (
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-red-100 text-red-800 border border-red-200">
                            <AlertTriangle className="h-3.5 w-3.5" /> Inadimplente
                        </span>
                    ) : statusLabel === 'canceled' || statusLabel === 'refunded' || statusLabel === 'expired' ? (
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-slate-100 text-slate-700 border border-slate-200">
                            {statusLabel === 'canceled'
                                ? 'Cancelada'
                                : statusLabel === 'refunded'
                                  ? 'Reembolsada'
                                  : 'Expirada'}
                        </span>
                    ) : (
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-100 text-amber-800 border border-amber-200">
                            <Clock className="h-3.5 w-3.5" /> Pendente
                        </span>
                    )}
                    <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setShowOverride((v) => !v)}
                    >
                        {showOverride ? 'Fechar Ajuste' : 'Ajuste Manual'}
                    </Button>
                </div>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
                <div className="bg-slate-50 p-3 rounded-lg border border-slate-100">
                    <span className="text-xs text-slate-500 block">Plano / Ciclo</span>
                    <span className="font-semibold text-slate-900">
                        {company.subscription_plan || 'PRO'} ({company.subscription_billing_cycle === 'monthly' ? 'Mensal' : 'Anual'})
                    </span>
                </div>
                <div className="bg-slate-50 p-3 rounded-lg border border-slate-100">
                    <span className="text-xs text-slate-500 block">Último Pagamento</span>
                    <span className="font-semibold text-slate-900">{formatDate(company.last_payment_at)}</span>
                </div>
                <div className="bg-slate-50 p-3 rounded-lg border border-slate-100">
                    <span className="text-xs text-slate-500 block">Vigência até</span>
                    <span className="font-semibold text-slate-900">{formatDate(company.subscription_current_period_end)}</span>
                </div>
                <div className="bg-slate-50 p-3 rounded-lg border border-slate-100">
                    <span className="text-xs text-slate-500 block">Stripe Customer</span>
                    <span className="font-mono text-xs text-slate-700 truncate block" title={company.stripe_customer_id || ''}>
                        {company.stripe_customer_id || 'Não vinculado'}
                    </span>
                </div>
            </div>

            {showOverride && (
                <div className="bg-amber-50/70 border border-amber-200 rounded-xl p-4 space-y-3">
                    <div className="flex items-center gap-2 text-amber-900 text-xs font-semibold">
                        <ShieldAlert className="h-4 w-4 text-amber-600" />
                        Ação administrativa auditada (registrada em payment_events)
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                        <div className="md:col-span-2">
                            <label
                                htmlFor="subscription-override-reason"
                                className="text-xs font-medium text-slate-700 block mb-1"
                            >
                                Motivo (obrigatório)
                            </label>
                            <input
                                id="subscription-override-reason"
                                type="text"
                                value={reason}
                                onChange={(e) => setReason(e.target.value)}
                                placeholder="Ex.: Cortesia comercial / pagamento via transferência..."
                                className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-purple-500/20"
                            />
                        </div>
                        <div>
                            <label
                                htmlFor="subscription-override-days"
                                className="text-xs font-medium text-slate-700 block mb-1"
                            >
                                Vigência (dias)
                            </label>
                            <input
                                id="subscription-override-days"
                                type="number"
                                min={1}
                                max={3650}
                                value={periodDays}
                                onChange={(e) => setPeriodDays(Number(e.target.value) || 365)}
                                className="w-full px-3 py-2 text-sm bg-white border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-purple-500/20"
                            />
                        </div>
                    </div>
                    <div className="flex flex-wrap gap-2 justify-end">
                        {isActive && (
                            <Button
                                variant="outline"
                                size="sm"
                                isLoading={saving}
                                onClick={() => handleManualAction(false)}
                                className="text-red-600 border-red-200 hover:bg-red-50"
                            >
                                Revogar Assinatura
                            </Button>
                        )}
                        <Button
                            size="sm"
                            isLoading={saving}
                            onClick={() => handleManualAction(true)}
                            className="bg-emerald-600 hover:bg-emerald-700"
                        >
                            Ativar Assinatura ({periodDays} dias)
                        </Button>
                    </div>
                </div>
            )}

            {/* Histórico recente de eventos */}
            <div>
                <h4 className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">
                    Últimos Eventos de Pagamento ({events.length})
                </h4>
                {events.length === 0 ? (
                    <p className="text-xs text-slate-400">Nenhum evento de checkout ou webhook registrado.</p>
                ) : (
                    <div className="divide-y divide-slate-100 border border-slate-100 rounded-lg overflow-hidden">
                        {events.slice(0, 5).map((ev) => (
                            <div key={ev.id} className="px-3 py-2 flex items-center justify-between text-xs bg-white">
                                <div className="flex items-center gap-2 min-w-0">
                                    <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 font-medium">
                                        {ev.provider}
                                    </span>
                                    <span className="font-mono text-slate-700 truncate">{ev.event_type}</span>
                                </div>
                                <div className="flex items-center gap-3 shrink-0 ml-2">
                                    <span className="font-medium text-slate-800">{formatCents(ev.amount_cents)}</span>
                                    <span className="text-slate-500">{ev.status}</span>
                                    <span className="text-slate-400">{formatDate(ev.created_at)}</span>
                                </div>
                            </div>
                        ))}
                    </div>
                )}
            </div>
        </div>
    );
}
