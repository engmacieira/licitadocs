import { useState, useEffect, useCallback } from 'react';
import { useForm } from 'react-hook-form';
import { toast } from 'sonner';
import { companyService } from '../../../services/companyService';
import { userService } from '../../../services/userService';
import api from '../../../services/api';
import type { AuthUser, CompanyUpdatePayload, Company, UserProfile } from '../../../types';
import { getApiErrorDetail, getApiErrorStatus } from '../../../utils/apiError';

export interface CompanyFormSchema {
    razao_social: string; cnpj: string; nome_fantasia: string;
    email_corporativo: string; telefone: string; responsavel_nome: string;
    cep: string; logradouro: string; numero: string; bairro: string;
    cidade: string; estado: string;
}

export interface ProfileFormSchema {
    nome: string; cpf: string; rg: string; celular: string;
    genero: string; nacionalidade: string; estado_civil: string; profissao: string;
}

export interface PasswordFormSchema {
    currentPassword: string;
    password: string;
    confirmPassword: string;
}

async function fetchCompanyAndProfileData(companyId: string) {
    const freshCompany = await companyService.getById(companyId);
    const { data: userData } = await api.get<UserProfile>('/users/me');
    return { freshCompany, userData };
}

export function useCompanySettingsData(currentCompany: Company | null, user: AuthUser | null) {
    const [statusFlags, setStatusFlags] = useState({
        data: false,
        contract: false,
        payment: false,
        approval: false,
        data_email_verified: false
    });

    const companyForm = useForm<CompanyFormSchema>();
    const profileForm = useForm<ProfileFormSchema>();
    const passwordForm = useForm<PasswordFormSchema>();

    const companyId = currentCompany?.id;
    const companyRazaoSocial = currentCompany?.razao_social;
    const companyCnpj = currentCompany?.cnpj;
    const userEmailVerified = user?.is_email_verified;
    const userEmail = user?.email;
    const userSub = user?.sub;

    const loadAllData = useCallback(async () => {
        if (!companyId) return;
        try {
            const { freshCompany, userData } = await fetchCompanyAndProfileData(companyId);
            setStatusFlags({
                data: freshCompany.is_data_completed || false,
                contract: freshCompany.is_contract_signed || false,
                payment: freshCompany.is_payment_active || false,
                approval: freshCompany.is_admin_verified || false,
                data_email_verified: freshCompany.is_email_verified || userEmailVerified || false
            });

            // Evita resetar se o formulário estiver sujo para não apagar o que o usuário está digitando
            if (!companyForm.formState.isDirty) {
                companyForm.reset({
                    razao_social: freshCompany.razao_social || freshCompany.name || companyRazaoSocial || '',
                    cnpj: freshCompany.cnpj || companyCnpj || '',
                    nome_fantasia: freshCompany.nome_fantasia || '',
                    email_corporativo: freshCompany.email_corporativo || userEmail || userSub || '',
                    telefone: freshCompany.telefone || '',
                    responsavel_nome: freshCompany.responsavel_nome || '',
                    cep: freshCompany.cep || '',
                    logradouro: freshCompany.logradouro || '',
                    numero: freshCompany.numero || '',
                    bairro: freshCompany.bairro || '',
                    cidade: freshCompany.cidade || '',
                    estado: freshCompany.estado || ''
                });
            }

            if (!profileForm.formState.isDirty) {
                profileForm.reset({
                    nome: userData.nome || userData.name || userData.full_name || '',
                    cpf: userData.cpf || userData.documento || '',
                    rg: userData.rg || '',
                    celular: userData.celular || '',
                    genero: userData.genero || '',
                    nacionalidade: userData.nacionalidade || '',
                    estado_civil: userData.estado_civil || '',
                    profissao: userData.profissao || ''
                });
            }
        } catch (error) {
            console.error("Erro ao carregar dados:", error);
        }
    }, [companyId, companyRazaoSocial, companyCnpj, userEmailVerified, userEmail, userSub, companyForm, profileForm]);

    useEffect(() => {
        if (!companyId) return;
        let cancelled = false;

        fetchCompanyAndProfileData(companyId)
            .then(({ freshCompany, userData }) => {
                if (cancelled) return;
                setStatusFlags({
                    data: freshCompany.is_data_completed || false,
                    contract: freshCompany.is_contract_signed || false,
                    payment: freshCompany.is_payment_active || false,
                    approval: freshCompany.is_admin_verified || false,
                    data_email_verified: freshCompany.is_email_verified || userEmailVerified || false
                });

                if (!companyForm.formState.isDirty) {
                    companyForm.reset({
                        razao_social: freshCompany.razao_social || freshCompany.name || companyRazaoSocial || '',
                        cnpj: freshCompany.cnpj || companyCnpj || '',
                        nome_fantasia: freshCompany.nome_fantasia || '',
                        email_corporativo: freshCompany.email_corporativo || userEmail || userSub || '',
                        telefone: freshCompany.telefone || '',
                        responsavel_nome: freshCompany.responsavel_nome || '',
                        cep: freshCompany.cep || '',
                        logradouro: freshCompany.logradouro || '',
                        numero: freshCompany.numero || '',
                        bairro: freshCompany.bairro || '',
                        cidade: freshCompany.cidade || '',
                        estado: freshCompany.estado || ''
                    });
                }

                if (!profileForm.formState.isDirty) {
                    profileForm.reset({
                        nome: userData.nome || userData.name || userData.full_name || '',
                        cpf: userData.cpf || userData.documento || '',
                        rg: userData.rg || '',
                        celular: userData.celular || '',
                        genero: userData.genero || '',
                        nacionalidade: userData.nacionalidade || '',
                        estado_civil: userData.estado_civil || '',
                        profissao: userData.profissao || ''
                    });
                }
            })
            .catch((error) => {
                if (!cancelled) {
                    console.error("Erro ao carregar dados:", error);
                }
            });

        return () => {
            cancelled = true;
        };
    }, [companyId, companyRazaoSocial, companyCnpj, userEmailVerified, userEmail, userSub, companyForm, profileForm]);

    const onSaveDetails = async (data: CompanyFormSchema) => {
        if (!currentCompany?.id) return;
        try {
            const payload: CompanyUpdatePayload = { ...data };
            await companyService.update(currentCompany.id, payload);
            await api.patch(`/companies/${currentCompany.id}/onboarding-step?step=data`);
            setStatusFlags(prev => ({ ...prev, data: true }));
            toast.success("Dados da empresa atualizados com sucesso!");
            // Após salvar, resetamos o estado de "dirty" com os novos dados
            companyForm.reset(data);
        } catch {
            toast.error("Erro ao salvar alterações.");
        }
    };

    const onSaveProfile = async (data: ProfileFormSchema) => {
        try {
            await api.patch('/users/me', data);
            toast.success("Perfil atualizado com sucesso!");
            profileForm.reset(data);
        } catch {
            toast.error("Erro ao atualizar o perfil.");
        }
    };

    const onChangePassword = async (data: PasswordFormSchema) => {
        if (data.password !== data.confirmPassword) {
            toast.error("As senhas novas não coincidem.");
            return;
        }
        try {
            await userService.updatePassword({
                current_password: data.currentPassword,
                new_password: data.password
            });
            toast.success("Senha alterada com sucesso!");
            passwordForm.reset();
        } catch (error: unknown) {
            const status = getApiErrorStatus(error);
            if (status === 401 || status === 403) {
                toast.error("Senha atual incorreta.");
            } else {
                toast.error("Erro ao alterar senha. Tente novamente.");
            }
        }
    };

    const handleResendVerification = async () => {
        const email = companyForm.getValues('email_corporativo');
        if (!email) {
            toast.error("Por favor, preencha o e-mail corporativo primeiro.");
            return;
        }
        const toastId = toast.loading("Enviando link de verificação...");
        try {
            await api.post('/auth/resend-verification', { email });
            toast.success("Link enviado com sucesso!", {
                id: toastId,
                description: "Verifique sua caixa de entrada e pasta de spam."
            });
        } catch (error: unknown) {
            toast.error(getApiErrorDetail(error) || "Erro ao reenviar e-mail. Tente novamente.", { id: toastId });
        }
    };

    return {
        statusFlags,
        companyForm,
        profileForm,
        passwordForm,
        onSaveDetails,
        onSaveProfile,
        onChangePassword,
        handleResendVerification,
        refreshData: loadAllData
    };
}
