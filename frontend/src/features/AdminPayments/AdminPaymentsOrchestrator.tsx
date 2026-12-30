import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
    CreditCard,
    CheckCircle2,
    Clock,
    AlertTriangle,
    TrendingUp,
    Search,
    RefreshCw,
    ExternalLink,
    Building2,
    History,
} from 'lucide-react';
import { toast } from 'sonner';

import api from '../../services/api';
import { paymentService } from '../../services/paymentService';
import type {
    AdminPaymentEvent,
    AdminPaymentOverview,
    Company,
} from '../../types';
import { StatsCard } from '../../components/ui/StatsCard';
import { Button } from '../../components/ui/Button';
import { Skeleton } from '../../components/ui/Skeleton';

const EVENTS_PER_PAGE = 50;
const COMPANIES_PAGE_SIZE = 500;

async function fetchAllAdminCompanies(): Promise<Company[]> {
    const all: Company[] = [];
    let skip = 0;
    while (true) {
        const { data } = await api.get<Company[]>('/admin/companies', {
            params: { skip, limit: COMPANIES_PAGE_SIZE },
        });
        all.push(...data);
        if (data.length < COMPANIES_PAGE_SIZE) {
            break;
        }
        skip += COMPANIES_PAGE_SIZE;
    }
    return all;
}

function formatCurrencyFromCents(cents?: number | null): string {
    const value = (cents ?? 0) / 100;
    return value.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

function formatDateTime(value?: string | null): string {
    if (!value) return '—';
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return '—';
    return d.toLocaleDateString('pt-BR', {
        day: '2-digit',
        month: '2-digit',
        year: 'numeric',
    });
}

function renderSubscriptionBadge(isActive?: boolean, status?: string | null) {
    if (isActive) {
        return (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-100 text-emerald-800 border border-emerald-200">
                <CheckCircle2 className="w-3 h-3" /> Ativa
            </span>
        );
    }
    const normalized = (status || 'pending').toLowerCase();
    if (normalized === 'past_due') {
        return (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-red-100 text-red-800 border border-red-200">
                <AlertTriangle className="w-3 h-3" /> Inadimplente
            </span>
        );
    }
    if (normalized === 'canceled' || normalized === 'refunded' || normalized === 'expired') {
        const labels: Record<string, string> = {
            canceled: 'Cancelada',
            refunded: 'Reembolsada',
            expired: 'Expirada',
        };
        return (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-700 border border-slate-200">
                {labels[normalized] || normalized}
            </span>
        );
    }
    return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800 border border-amber-200">
            <Clock className="w-3 h-3" /> Pendente
        </span>
    );
}

/**
 * Orquestrador da tela administrativa Financeiro & Assinaturas (/admin/payments).
 * Exibe KPIs de receita/assinaturas, carteira completa filtrável por status de pagamento
 * e trilha paginada de eventos/webhooks Stripe.
 */
export function AdminPaymentsOrchestrator() {
    const navigate = useNavigate();

    const [loading, setLoading] = useState(true);
    const [eventsLoading, setEventsLoading] = useState(false);
    const [overview, setOverview] = useState<AdminPaymentOverview | null>(null);
    const [companies, setCompanies] = useState<Company[]>([]);
    const [events, setEvents] = useState<AdminPaymentEvent[]>([]);
    const [eventsTotal, setEventsTotal] = useState(0);
    const [eventsPage, setEventsPage] = useState(1);

    const [activeTab, setActiveTab] = useState<'subscriptions' | 'events'>('subscriptions');
    const [searchTerm, setSearchTerm] = useState('');
    const [statusFilter, setStatusFilter] = useState<string>('all');

    const loadGenerationRef = useRef(0);

    const fetchAllData = useCallback(async (page: number) => {
        const gen = ++loadGenerationRef.current;
        try {
            const [overviewData, companiesData, eventsData] = await Promise.all([
                paymentService.getAdminOverview(),
                fetchAllAdminCompanies(),
                paymentService.getAdminEvents({
                    skip: (page - 1) * EVENTS_PER_PAGE,
                    limit: EVENTS_PER_PAGE,
                }),
            ]);
            if (gen !== loadGenerationRef.current) return;
            setOverview(overviewData);
            setCompanies(companiesData);
            setEvents(eventsData.items);
            setEventsTotal(eventsData.total);
        } catch (error) {
            if (gen !== loadGenerationRef.current) return;
            console.error(error);
            toast.error('Erro ao carregar dados financeiros.');
        } finally {
            if (gen === loadGenerationRef.current) {
                setLoading(false);
                setEventsLoading(false);
            }
        }
    }, []);

    useEffect(() => {
        let active = true;
        const gen = ++loadGenerationRef.current;
        Promise.all([
            paymentService.getAdminOverview(),
            fetchAllAdminCompanies(),
            paymentService.getAdminEvents({ skip: 0, limit: EVENTS_PER_PAGE }),
        ])
            .then(([overviewData, companiesData, eventsData]) => {
                if (!active || gen !== loadGenerationRef.current) return;
                setOverview(overviewData);
                setCompanies(companiesData);
                setEvents(eventsData.items);
                setEventsTotal(eventsData.total);
            })
            .catch((error) => {
                if (!active || gen !== loadGenerationRef.current) return;
                console.error(error);
                toast.error('Erro ao carregar dados financeiros.');
            })
            .finally(() => {
                if (active && gen === loadGenerationRef.current) {
                    setLoading(false);
                }
            });

        return () => {
            active = false;
        };
    }, []);

    const handleRefresh = () => {
        setLoading(true);
        fetchAllData(eventsPage);
    };

    const handleEventsPageChange = async (nextPage: number) => {
        setEventsLoading(true);
        const gen = ++loadGenerationRef.current;
        try {
            const eventsData = await paymentService.getAdminEvents({
                skip: (nextPage - 1) * EVENTS_PER_PAGE,
                limit: EVENTS_PER_PAGE,
            });
            if (gen !== loadGenerationRef.current) return;
            setEventsPage(nextPage);
            setEvents(eventsData.items);
            setEventsTotal(eventsData.total);
        } catch (error) {
            if (gen !== loadGenerationRef.current) return;
            console.error(error);
            toast.error('Erro ao carregar página de eventos.');
        } finally {
            if (gen === loadGenerationRef.current) {
                setEventsLoading(false);
            }
        }
    };

    const totalEventPages = Math.max(1, Math.ceil(eventsTotal / EVENTS_PER_PAGE));

    const filteredCompanies = useMemo(() => {
        const term = searchTerm.trim().toLowerCase();
        return companies.filter((c) => {
            const matchesText =
                !term ||
                (c.razao_social || c.name || '').toLowerCase().includes(term) ||
                (c.cnpj || '').includes(term);

            if (!matchesText) return false;
            if (statusFilter === 'all') return true;
            if (statusFilter === 'active') return Boolean(c.is_payment_active);
            const normalized = (c.subscription_status || 'pending').toLowerCase();
            return !c.is_payment_active && normalized === statusFilter;
        });
    }, [companies, searchTerm, statusFilter]);

    return (
        <div className="space-y-6 animate-in fade-in duration-500 pb-10">
            {/* Cabeçalho */}
            <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
                <div>
                    <h1 className="text-2xl font-bold text-slate-900">Financeiro &amp; Assinaturas</h1>
                    <p className="text-sm text-slate-500">
                        Acompanhamento de cobranças Stripe, vigência das empresas e eventos de webhook.
                    </p>
                </div>
                <Button variant="outline" onClick={handleRefresh} disabled={loading || eventsLoading}>
                    <RefreshCw className={`mr-2 h-4 w-4 ${loading || eventsLoading ? 'animate-spin' : ''}`} />
                    Atualizar
                </Button>
            </div>

            {/* KPIs */}
            {loading && !overview ? (
                <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                    {[1, 2, 3, 4].map((i) => (
                        <Skeleton key={i} className="h-28 w-full rounded-xl" />
                    ))}
                </div>
            ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                    <StatsCard
                        title="Assinaturas Ativas"
                        value={overview?.active_subscriptions ?? 0}
                        icon={CheckCircle2}
                        description={`De ${overview?.total_companies ?? 0} empresas na base`}
                        color="green"
                    />
                    <StatsCard
                        title="Pendentes / Inadimplentes"
                        value={(overview?.pending_subscriptions ?? 0) + (overview?.past_due_subscriptions ?? 0)}
                        icon={AlertTriangle}
                        description={`${overview?.past_due_subscriptions ?? 0} inadimplentes`}
                        color={(overview?.past_due_subscriptions ?? 0) > 0 ? 'red' : 'amber'}
                    />
                    <StatsCard
                        title="MRR Estimado"
                        value={formatCurrencyFromCents(overview?.estimated_mrr_cents)}
                        icon={TrendingUp}
                        description={`ARR: ${formatCurrencyFromCents(overview?.estimated_annual_revenue_cents)}`}
                        color="blue"
                    />
                    <StatsCard
                        title="Receita Confirmada (Mês)"
                        value={formatCurrencyFromCents(overview?.confirmed_revenue_month_cents)}
                        icon={CreditCard}
                        description="Eventos pagos no mês atual"
                        color="indigo"
                    />
                </div>
            )}

            {/* Abas */}
            <div className="flex items-center gap-2 border-b border-slate-200">
                <button
                    type="button"
                    onClick={() => setActiveTab('subscriptions')}
                    className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors flex items-center gap-2 ${
                        activeTab === 'subscriptions'
                            ? 'border-purple-600 text-purple-700'
                            : 'border-transparent text-slate-500 hover:text-slate-700'
                    }`}
                >
                    <Building2 className="h-4 w-4" />
                    Assinaturas ({companies.length})
                </button>
                <button
                    type="button"
                    onClick={() => setActiveTab('events')}
                    className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors flex items-center gap-2 ${
                        activeTab === 'events'
                            ? 'border-purple-600 text-purple-700'
                            : 'border-transparent text-slate-500 hover:text-slate-700'
                    }`}
                >
                    <History className="h-4 w-4" />
                    Eventos &amp; Webhooks ({eventsTotal})
                </button>
            </div>

            {activeTab === 'subscriptions' ? (
                <div className="space-y-4">
                    {/* Filtros */}
                    <div className="bg-white p-4 rounded-xl border border-slate-200 flex flex-col md:flex-row gap-4 justify-between">
                        <div className="relative flex-1 max-w-md">
                            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                            <input
                                type="text"
                                value={searchTerm}
                                onChange={(e) => setSearchTerm(e.target.value)}
                                placeholder="Buscar por Razão Social ou CNPJ..."
                                className="w-full pl-9 pr-4 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-purple-500/20"
                            />
                        </div>
                        <div className="flex flex-wrap gap-2">
                            {[
                                { id: 'all', label: 'Todas' },
                                { id: 'active', label: 'Ativas' },
                                { id: 'pending', label: 'Pendentes' },
                                { id: 'past_due', label: 'Inadimplentes' },
                                { id: 'canceled', label: 'Canceladas' },
                                { id: 'refunded', label: 'Reembolsadas' },
                            ].map((opt) => (
                                <button
                                    key={opt.id}
                                    type="button"
                                    onClick={() => setStatusFilter(opt.id)}
                                    className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                                        statusFilter === opt.id
                                            ? 'bg-purple-600 text-white'
                                            : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                                    }`}
                                >
                                    {opt.label}
                                </button>
                            ))}
                        </div>
                    </div>

                    {/* Tabela de Assinaturas */}
                    <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
                        {loading ? (
                            <div className="p-6 space-y-3">
                                {[1, 2, 3, 4].map((i) => (
                                    <Skeleton key={i} className="h-12 w-full rounded-lg" />
                                ))}
                            </div>
                        ) : filteredCompanies.length === 0 ? (
                            <div className="p-12 text-center text-slate-500">
                                Nenhuma empresa encontrada com os filtros selecionados.
                            </div>
                        ) : (
                            <div className="overflow-x-auto">
                                <table className="min-w-full divide-y divide-slate-100">
                                    <thead className="bg-slate-50/50">
                                        <tr>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Empresa</th>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Plano</th>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Status</th>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Último Pgto</th>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Vigência até</th>
                                            <th className="px-6 py-3 text-right text-xs font-medium text-slate-500 uppercase">Ações</th>
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-slate-100">
                                        {filteredCompanies.map((company) => (
                                            <tr key={company.id} className="hover:bg-slate-50 transition-colors">
                                                <td className="px-6 py-4 whitespace-nowrap">
                                                    <div className="text-sm font-medium text-slate-900">
                                                        {company.razao_social || company.name}
                                                    </div>
                                                    <div className="text-xs text-slate-500 font-mono">
                                                        {company.cnpj}
                                                    </div>
                                                </td>
                                                <td className="px-6 py-4 whitespace-nowrap text-sm text-slate-700">
                                                    <span className="font-medium">{company.subscription_plan || 'PRO'}</span>
                                                    <span className="text-xs text-slate-400 ml-1">
                                                        ({company.subscription_billing_cycle === 'monthly' ? 'Mensal' : 'Anual'})
                                                    </span>
                                                </td>
                                                <td className="px-6 py-4 whitespace-nowrap">
                                                    {renderSubscriptionBadge(company.is_payment_active, company.subscription_status)}
                                                </td>
                                                <td className="px-6 py-4 whitespace-nowrap text-sm text-slate-600">
                                                    {formatDateTime(company.last_payment_at)}
                                                </td>
                                                <td className="px-6 py-4 whitespace-nowrap text-sm text-slate-600">
                                                    {formatDateTime(company.subscription_current_period_end)}
                                                </td>
                                                <td className="px-6 py-4 whitespace-nowrap text-right">
                                                    <Button
                                                        variant="ghost"
                                                        size="sm"
                                                        onClick={() => navigate(`/admin/companies/${company.id}`)}
                                                        className="text-slate-500 hover:text-purple-700"
                                                    >
                                                        Gerenciar
                                                    </Button>
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        )}
                    </div>
                </div>
            ) : (
                /* Tabela de Eventos e Webhooks */
                <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
                    {loading || eventsLoading ? (
                        <div className="p-6 space-y-3">
                            {[1, 2, 3, 4].map((i) => (
                                <Skeleton key={i} className="h-12 w-full rounded-lg" />
                            ))}
                        </div>
                    ) : events.length === 0 ? (
                        <div className="p-12 text-center text-slate-500">
                            Nenhum evento de pagamento registrado ainda.
                        </div>
                    ) : (
                        <>
                            <div className="overflow-x-auto">
                                <table className="min-w-full divide-y divide-slate-100">
                                    <thead className="bg-slate-50/50">
                                        <tr>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Data</th>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Empresa</th>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Provedor</th>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Evento</th>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Valor</th>
                                            <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase">Status</th>
                                            <th className="px-6 py-3 text-right text-xs font-medium text-slate-500 uppercase">Recibo</th>
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-slate-100">
                                        {events.map((ev) => (
                                            <tr key={ev.id} className="hover:bg-slate-50">
                                                <td className="px-6 py-3 whitespace-nowrap text-xs text-slate-600">
                                                    {formatDateTime(ev.created_at)}
                                                </td>
                                                <td className="px-6 py-3 whitespace-nowrap">
                                                    <div className="text-sm font-medium text-slate-900">
                                                        {ev.company_name || '—'}
                                                    </div>
                                                    {ev.company_cnpj && (
                                                        <div className="text-xs text-slate-400 font-mono">{ev.company_cnpj}</div>
                                                    )}
                                                </td>
                                                <td className="px-6 py-3 whitespace-nowrap">
                                                    <span className="px-2 py-0.5 text-xs font-medium rounded bg-slate-100 text-slate-700">
                                                        {ev.provider}
                                                    </span>
                                                </td>
                                                <td className="px-6 py-3 whitespace-nowrap text-xs font-mono text-slate-700">
                                                    {ev.event_type}
                                                </td>
                                                <td className="px-6 py-3 whitespace-nowrap text-sm font-medium text-slate-900">
                                                    {ev.amount_cents != null ? formatCurrencyFromCents(ev.amount_cents) : '—'}
                                                </td>
                                                <td className="px-6 py-3 whitespace-nowrap text-xs font-medium text-slate-700">
                                                    {ev.status}
                                                </td>
                                                <td className="px-6 py-3 whitespace-nowrap text-right">
                                                    {ev.receipt_url ? (
                                                        <a
                                                            href={ev.receipt_url}
                                                            target="_blank"
                                                            rel="noopener noreferrer"
                                                            className="inline-flex items-center gap-1 text-xs text-blue-600 hover:underline"
                                                        >
                                                            Ver <ExternalLink className="h-3 w-3" />
                                                        </a>
                                                    ) : (
                                                        <span className="text-xs text-slate-300">—</span>
                                                    )}
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>

                            {totalEventPages > 1 && (
                                <div className="px-6 py-4 bg-slate-50 border-t border-slate-100 flex items-center justify-between">
                                    <div className="text-xs text-slate-500">
                                        Página <span className="font-semibold">{eventsPage}</span> de{' '}
                                        <span className="font-semibold">{totalEventPages}</span> ({eventsTotal} eventos)
                                    </div>
                                    <div className="flex gap-2">
                                        <Button
                                            variant="outline"
                                            size="sm"
                                            disabled={eventsPage <= 1 || eventsLoading}
                                            onClick={() => handleEventsPageChange(eventsPage - 1)}
                                            className="bg-white"
                                        >
                                            Anterior
                                        </Button>
                                        <Button
                                            variant="outline"
                                            size="sm"
                                            disabled={eventsPage >= totalEventPages || eventsLoading}
                                            onClick={() => handleEventsPageChange(eventsPage + 1)}
                                            className="bg-white"
                                        >
                                            Próximo
                                        </Button>
                                    </div>
                                </div>
                            )}
                        </>
                    )}
                </div>
            )}
        </div>
    );
}
