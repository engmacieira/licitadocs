/** Payload decodificado do token JWT do utilizador autenticado. */
export interface AuthUser {
    sub: string;
    role: string;
    id: string;
    user_id: string;
    exp?: number;
    email?: string;
    is_email_verified?: boolean;
}

/** Perfil completo do utilizador autenticado. */
export interface UserProfile {
    id: string;
    email: string;
    is_active: boolean;
    is_email_verified: boolean;
    role: string;
    nome?: string;
    name?: string;
    full_name?: string;
    nome_completo?: string;
    cpf?: string;
    documento?: string;
    rg?: string;
    celular?: string;
    genero?: string;
    nacionalidade?: string;
    estado_civil?: string;
    profissao?: string;
    cargo_profissao?: string;
}

export interface MemberResponse {
    user_id: string;
    name: string | null;
    email: string;
    role: string;
    status: boolean;
    joined_at: string;
}

export interface InvitePayload {
    email: string;
    role: 'MASTER' | 'VIEWER';
}

export interface InviteResponse {
    user_id: string;
    email: string;
    role: string;
    message: string;
}

export interface PasswordUpdatePayload {
    current_password: string;
    new_password: string;
}
