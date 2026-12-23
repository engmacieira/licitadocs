/** Representa uma mensagem, ticket ou alerta do sistema no Inbox / Central de Ajuda. */
export interface InboxMessage {
    id: string;
    company_id?: string;
    company_name?: string;
    sender_id?: string;
    sender_name?: string;
    subject?: string | null;
    content?: string;
    message_type?: 'chat' | 'system' | 'action_required' | string;
    parent_id?: string | null;
    is_parent?: boolean;
    is_read?: boolean;
    is_resolved?: boolean;
    created_at?: string;
}
