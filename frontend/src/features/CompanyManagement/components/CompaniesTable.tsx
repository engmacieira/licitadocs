import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Building2, CheckCircle2, XCircle, ShieldCheck } from 'lucide-react';

import { Button } from '../../../components/ui/Button';
import { Skeleton } from '../../../components/ui/Skeleton';
import type { Company } from '../../../types';

interface CompaniesTableProps {
    /** Lista de empresas já filtradas pelo Orquestrador. */
    companies: Array<Pick<Company, 'id' | 'cnpj'> & Partial<Company>>;
    /** Indica se os dados ainda estão a ser carregados da API. */
    loading: boolean;
}

/**
 * Componente visual responsável por renderizar a tabela com a carteira de clientes.
 * Exibe o progresso do onboarding (steps), o badge dedicado de assinatura/pagamento
 * e os badges de status final de cada empresa.
 */
export function CompaniesTable({ companies, loading }: CompaniesTableProps) {
    const navigate = useNavigate();
    const [currentPage, setCurrentPage] = useState(1);
    const [prevCompaniesLength, setPrevCompaniesLength] = useState(companies.length);
    const ITEMS_PER_PAGE = 20;

    if (prevCompaniesLength !== companies.length) {
        setPrevCompaniesLength(companies.length);
        setCurrentPage(1);
    }

    const totalPages = Math.ceil(companies.length / ITEMS_PER_PAGE);
    const startIndex = (currentPage - 1) * ITEMS_PER_PAGE;
    const paginatedCompanies = companies.slice(startIndex, startIndex + ITEMS_PER_PAGE);

    const renderSubscriptionBadge = (company: Partial<Company>) => {
        if (company.is_payment_active) {
            return (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-100 text-emerald-800 border border-emerald-200">
                    Ativa
                </span>
            );
        }
        const status = (company.subscription_status || 'pending').toLowerCase();
        if (status === 'past_due') {
            return (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-red-100 text-red-800 border border-red-200">
                    Inadimplente
                </span>
            );
        }
        if (status === 'canceled' || status === 'refunded' || status === 'expired') {
            const labels: Record<string, string> = {
                canceled: 'Cancelada',
                refunded: 'Reembolsada',
                expired: 'Expirada',
            };
            return (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-700 border border-slate-200">
                    {labels[status]}
                </span>
            );
        }
        return (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800 border border-amber-200">
                Pendente
            </span>
        );
    };

    const renderStatusBadge = (company: Partial<Company>) => {
        if (!company.is_admin_verified) {
            return (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800 border border-amber-200">
                    <ShieldCheck className="w-3 h-3" /> Validar Docs
                </span>
            );
        }
        if (!company.is_payment_active) {
            return (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-red-100 text-red-800 border border-red-200">
                    <XCircle className="w-3 h-3" /> Pagamento
                </span>
            );
        }
        return (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-green-100 text-green-800 border border-green-200">
                <CheckCircle2 className="w-3 h-3" /> Regular
            </span>
        );
    };

    return (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden flex flex-col">
            {loading ? (
                <div className="p-6 space-y-4">
                    {[1, 2, 3, 4, 5].map(i => <Skeleton key={i} className="h-12 w-full rounded-lg" />)}
                </div>
            ) : companies.length === 0 ? (
                <div className="p-12 text-center text-slate-500">
                    <Building2 className="h-12 w-12 mx-auto text-slate-300 mb-3" />
                    <p>Nenhuma empresa encontrada com os filtros atuais.</p>
                </div>
            ) : (
                <>
                    <div className="overflow-x-auto custom-scrollbar">
                        <table className="min-w-full divide-y divide-slate-100">
                            <thead className="bg-slate-50/50">
                                <tr>
                                    <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">Empresa</th>
                                    <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">CNPJ</th>
                                    <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">Etapas</th>
                                    <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">Assinatura</th>
                                    <th className="px-6 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">Status Final</th>
                                    <th className="px-6 py-3 text-right text-xs font-medium text-slate-500 uppercase tracking-wider">Ações</th>
                                </tr>
                            </thead>
                            <tbody className="bg-white divide-y divide-slate-100">
                                {paginatedCompanies.map((company) => (
                                    <tr key={company.id} className="hover:bg-slate-50 transition-colors group">
                                        <td className="px-6 py-4 whitespace-nowrap">
                                            <div className="flex items-center">
                                                <div className="h-10 w-10 rounded-full bg-blue-100 flex items-center justify-center text-blue-700 font-bold shrink-0">
                                                    {(company.razao_social || company.name || '?')[0].toUpperCase()}
                                                </div>
                                                <div className="ml-4">
                                                    <div className="text-sm font-medium text-slate-900">{company.razao_social || company.name}</div>
                                                    <div className="text-xs text-slate-500">{company.email_corporativo || "Sem e-mail"}</div>
                                                </div>
                                            </div>
                                        </td>
                                        <td className="px-6 py-4 whitespace-nowrap text-sm text-slate-500 font-mono">
                                            {company.cnpj}
                                        </td>
                                        <td className="px-6 py-4 whitespace-nowrap">
                                            <div className="flex gap-2">
                                                <StepDot done={Boolean(company.is_contract_signed)} title="Contrato" />
                                                <StepDot done={Boolean(company.is_payment_active)} title="Pagamento" />
                                                <StepDot done={Boolean(company.is_admin_verified)} title="Validação Admin" />
                                            </div>
                                        </td>
                                        <td className="px-6 py-4 whitespace-nowrap">
                                            {renderSubscriptionBadge(company)}
                                        </td>
                                        <td className="px-6 py-4 whitespace-nowrap">
                                            {renderStatusBadge(company)}
                                        </td>
                                        <td className="px-6 py-4 whitespace-nowrap text-right text-sm font-medium">
                                            <Button
                                                variant="ghost"
                                                size="sm"
                                                onClick={() => navigate(`/admin/companies/${company.id}`)}
                                                className="text-slate-400 hover:text-blue-600"
                                            >
                                                Gerenciar
                                            </Button>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>

                    {totalPages > 1 && (
                        <div className="px-6 py-4 bg-slate-50 border-t border-slate-100 flex items-center justify-between mt-auto">
                            <div className="text-sm text-slate-500">
                                Mostrando <span className="font-medium">{startIndex + 1}</span> a <span className="font-medium">{Math.min(startIndex + ITEMS_PER_PAGE, companies.length)}</span> de <span className="font-medium">{companies.length}</span> empresas
                            </div>
                            <div className="flex gap-2">
                                <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={() => setCurrentPage((p: number) => Math.max(1, p - 1))}
                                    disabled={currentPage === 1}
                                    className="bg-white"
                                >
                                    Anterior
                                </Button>
                                <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={() => setCurrentPage((p: number) => Math.min(totalPages, p + 1))}
                                    disabled={currentPage === totalPages}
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
    );
}

function StepDot({ done, title }: { done: boolean; title: string }) {
    return (
        <div
            className={`w-3 h-3 rounded-full ${done ? 'bg-green-500' : 'bg-slate-200'}`}
            title={`${title}: ${done ? 'Concluído' : 'Pendente'}`}
        />
    );
}
