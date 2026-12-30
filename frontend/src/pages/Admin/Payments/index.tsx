import { AdminPaymentsOrchestrator } from '../../../features/AdminPayments/AdminPaymentsOrchestrator';

/**
 * Página administrativa Financeiro & Assinaturas (/admin/payments).
 * Ponto de roteamento que delega toda a lógica para AdminPaymentsOrchestrator.
 */
export function AdminPaymentsPage() {
    return <AdminPaymentsOrchestrator />;
}
