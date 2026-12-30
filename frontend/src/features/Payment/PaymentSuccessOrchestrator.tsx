import { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Clock, AlertCircle, RefreshCw, ArrowLeft, Loader2 } from 'lucide-react';
import { toast } from 'sonner';

import { useAuth } from '../../contexts/AuthContext';
import { paymentService } from '../../services/paymentService';
import { Button } from '../../components/ui/Button';
import { PaymentSuccess } from './components/PaymentSuccess';

type VerificationState = 'loading' | 'confirmed' | 'pending' | 'error';

const POLL_INTERVAL_MS = 2500;
const MAX_POLL_ATTEMPTS = 12; // ~30 segundos

/**
 * Orquestrador da página de retorno do Stripe Checkout (/payment/success).
 * Lê session_id/order_nsu e realiza polling automático curto na API até
 * o webhook Stripe confirmar a ativação da assinatura.
 */
export function PaymentSuccessOrchestrator() {
    const navigate = useNavigate();
    const [searchParams] = useSearchParams();
    const { currentCompany, loading: authLoading, reloadContext } = useAuth();

    const companyId = currentCompany?.id;
    const legalName = currentCompany?.razao_social || 'Sua Empresa';

    const sessionId = searchParams.get('session_id');
    const orderNsu = searchParams.get('order_nsu');
    const queryReceiptUrl = searchParams.get('receipt_url');
    const mode = searchParams.get('mode');

    const [verificationState, setVerificationState] = useState<VerificationState>('loading');
    const [receiptUrl, setReceiptUrl] = useState<string | null>(queryReceiptUrl);
    const [isPolling, setIsPolling] = useState(false);
    const pollAttemptsRef = useRef(0);
    const requestGenRef = useRef(0);
    const pollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

    const clearPollTimer = useCallback(() => {
        if (pollTimerRef.current) {
            clearTimeout(pollTimerRef.current);
            pollTimerRef.current = null;
        }
    }, []);

    const checkStatusOnce = useCallback(
        async (gen: number): Promise<VerificationState | 'stale'> => {
            if (!companyId) {
                if (gen === requestGenRef.current) {
                    setVerificationState('error');
                }
                return 'error';
            }

            try {
                const response = await paymentService.getStatus(companyId);
                if (gen !== requestGenRef.current) return 'stale';

                if (response.latest_receipt_url) {
                    setReceiptUrl(response.latest_receipt_url);
                }
                if (response.is_payment_active) {
                    clearPollTimer();
                    setIsPolling(false);
                    setVerificationState('confirmed');
                    await reloadContext().catch(() => undefined);
                    return 'confirmed';
                }
                setVerificationState('pending');
                return 'pending';
            } catch (error) {
                if (gen !== requestGenRef.current) return 'stale';
                console.error(error);
                setIsPolling(false);
                setVerificationState('error');
                toast.error('Erro ao verificar pagamento', {
                    description: 'Não foi possível consultar o status da sua assinatura.',
                });
                return 'error';
            }
        },
        [companyId, reloadContext, clearPollTimer],
    );

    const runPollCycle = useCallback(async () => {
        const poll = async () => {
            const gen = ++requestGenRef.current;
            const state = await checkStatusOnce(gen);
            if (state === 'stale' || gen !== requestGenRef.current) return;

            if (state === 'pending' && mode !== 'sandbox' && pollAttemptsRef.current < MAX_POLL_ATTEMPTS) {
                pollAttemptsRef.current += 1;
                setIsPolling(true);
                pollTimerRef.current = setTimeout(() => {
                    void poll();
                }, POLL_INTERVAL_MS);
            } else {
                setIsPolling(false);
            }
        };

        await poll();
    }, [checkStatusOnce, mode]);

    const handleManualVerify = useCallback(async () => {
        clearPollTimer();
        setIsPolling(false);
        setVerificationState('loading');
        await runPollCycle();
    }, [clearPollTimer, runPollCycle]);

    useEffect(() => {
        if (authLoading || !companyId) {
            return;
        }

        pollAttemptsRef.current = 0;
        void runPollCycle();

        return () => {
            requestGenRef.current += 1;
            clearPollTimer();
        };
    }, [authLoading, companyId, runPollCycle, clearPollTimer]);

    const effectiveVerificationState: VerificationState = !authLoading && !companyId ? 'error' : verificationState;

    if (effectiveVerificationState === 'loading') {
        return (
            <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center p-4">
                <div className="bg-white p-8 rounded-2xl shadow-xl text-center max-w-md w-full border border-slate-200">
                    <div className="h-16 w-16 bg-blue-50 rounded-full flex items-center justify-center mx-auto mb-5">
                        <Loader2 className="h-8 w-8 text-blue-600 animate-spin" />
                    </div>
                    <h2 className="text-xl font-bold text-slate-900 mb-2">
                        Verificando pagamento...
                    </h2>
                    <p className="text-sm text-slate-600">
                        Estamos confirmando a ativação da sua assinatura junto ao servidor.
                    </p>
                    {(sessionId || orderNsu) && (
                        <p className="mt-4 text-xs text-slate-400 font-mono truncate">
                            Referência: {sessionId || orderNsu}
                        </p>
                    )}
                </div>
            </div>
        );
    }

    if (effectiveVerificationState === 'confirmed') {
        return (
            <PaymentSuccess
                legalName={legalName}
                receiptUrl={receiptUrl}
                onGoToDashboard={() => navigate('/dashboard')}
            />
        );
    }

    if (effectiveVerificationState === 'pending') {
        return (
            <div className="min-h-screen bg-amber-50/50 flex flex-col items-center justify-center p-4">
                <div className="bg-white p-8 rounded-2xl shadow-xl text-center max-w-md w-full border border-amber-200">
                    <div className="h-16 w-16 bg-amber-100 rounded-full flex items-center justify-center mx-auto mb-5">
                        <Clock className="h-8 w-8 text-amber-600" />
                    </div>
                    <h2 className="text-2xl font-bold text-slate-900 mb-2">
                        Pagamento em processamento
                    </h2>
                    <p className="text-slate-600 text-sm mb-4">
                        Recebemos seu retorno do Stripe, mas a confirmação do pagamento (especialmente via PIX) ainda está sendo processada.
                    </p>
                    {isPolling && (
                        <p className="text-xs text-amber-700 font-medium mb-4 flex items-center justify-center gap-1.5">
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            Verificando confirmação automaticamente...
                        </p>
                    )}

                    {(sessionId || orderNsu || mode) && (
                        <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 mb-6 text-left text-xs text-slate-500 space-y-1">
                            {sessionId && <p className="truncate"><span className="font-semibold">Sessão Stripe:</span> {sessionId}</p>}
                            {orderNsu && <p><span className="font-semibold">Pedido:</span> {orderNsu}</p>}
                            {mode && <p><span className="font-semibold">Modo:</span> {mode}</p>}
                        </div>
                    )}

                    <div className="space-y-3">
                        <Button onClick={handleManualVerify} className="w-full" size="lg">
                            <RefreshCw className="mr-2 h-4 w-4" />
                            Verificar novamente
                        </Button>
                        <Button
                            variant="outline"
                            onClick={() => navigate('/payment')}
                            className="w-full"
                        >
                            <ArrowLeft className="mr-2 h-4 w-4" />
                            Voltar para Pagamento
                        </Button>
                    </div>
                </div>
            </div>
        );
    }

    return (
        <div className="min-h-screen bg-red-50/40 flex flex-col items-center justify-center p-4">
            <div className="bg-white p-8 rounded-2xl shadow-xl text-center max-w-md w-full border border-red-100">
                <div className="h-16 w-16 bg-red-100 rounded-full flex items-center justify-center mx-auto mb-5">
                    <AlertCircle className="h-8 w-8 text-red-600" />
                </div>
                <h2 className="text-2xl font-bold text-slate-900 mb-2">
                    Não foi possível confirmar
                </h2>
                <p className="text-slate-600 text-sm mb-6">
                    Ocorreu um erro ao verificar o status do seu pagamento. Você pode tentar novamente ou retornar à página de pagamento.
                </p>

                <div className="space-y-3">
                    <Button onClick={handleManualVerify} className="w-full" size="lg">
                        <RefreshCw className="mr-2 h-4 w-4" />
                        Tentar novamente
                    </Button>
                    <Button
                        variant="outline"
                        onClick={() => navigate('/payment')}
                        className="w-full"
                    >
                        <ArrowLeft className="mr-2 h-4 w-4" />
                        Voltar para Pagamento
                    </Button>
                </div>
            </div>
        </div>
    );
}
