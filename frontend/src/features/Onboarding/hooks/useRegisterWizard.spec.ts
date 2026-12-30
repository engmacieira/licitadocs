import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Session } from '@supabase/supabase-js';
import { useRegisterWizard } from './useRegisterWizard';
import { authService } from '../../../services/authService';
import { supabase } from '../../../services/supabase';

const mockNavigate = vi.fn();
const mockSignIn = vi.fn();
const mockReloadContext = vi.fn();

vi.mock('react-router-dom', () => ({
  useNavigate: () => mockNavigate,
}));

vi.mock('../../../contexts/AuthContext', () => ({
  useAuth: () => ({
    signIn: mockSignIn,
    reloadContext: mockReloadContext,
  }),
}));

vi.mock('../../../services/authService', () => ({
  authService: {
    oauthRegister: vi.fn(),
    register: vi.fn(),
  },
}));

vi.mock('../../../services/supabase', () => ({
  supabase: {
    auth: {
      getSession: vi.fn(),
      signInWithOAuth: vi.fn(),
    },
  },
}));

vi.mock('sonner', () => ({
  toast: {
    info: vi.fn(),
    success: vi.fn(),
    error: vi.fn(),
  },
}));

function createMockOAuthSession(): Session {
  return {
    access_token: 'supabase-oauth-access-token-123',
    refresh_token: 'refresh-token',
    expires_in: 3600,
    token_type: 'bearer',
    user: {
      id: '11111111-1111-1111-1111-111111111111',
      email: 'oauth.user@example.com',
      app_metadata: {},
      user_metadata: {},
      aud: 'authenticated',
      created_at: '2026-12-30T00:00:00Z',
    },
  } as Session;
}

describe('useRegisterWizard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const store = new Map<string, string>();
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => {
        store.set(key, value);
      },
      removeItem: (key: string) => {
        store.delete(key);
      },
      clear: () => {
        store.clear();
      },
    });
  });

  it('submete cadastro OAuth sem campos de senha e envia o Bearer token do Supabase', async () => {
    const mockSession = createMockOAuthSession();
    vi.mocked(supabase.auth.getSession).mockResolvedValue({
      data: { session: mockSession },
      error: null,
    });
    vi.mocked(authService.oauthRegister).mockResolvedValue({
      access_token: 'app-session-jwt',
      token_type: 'bearer',
    });

    const { result } = renderHook(() => useRegisterWizard());

    await waitFor(() => {
      expect(result.current.oauthSession).not.toBeNull();
    });

    const pdf = new File(['%PDF-1.4'], 'doc.pdf', { type: 'application/pdf' });

    act(() => {
      result.current.formMethods.setValue('cnpj', '11.222.333/0001-81');
      result.current.formMethods.setValue('legalName', 'Empresa OAuth LTDA');
      result.current.formMethods.setValue('responsibleName', 'Maria Silva');
      result.current.formMethods.setValue('cpf', '529.982.247-25');
      result.current.updateFile('socialContract', pdf);
      result.current.updateFile('cnpjCard', pdf);
      result.current.updateFile('responsibleDoc', pdf);
    });

    await act(async () => {
      await result.current.formMethods.handleSubmit(result.current.onSubmit)();
    });

    expect(authService.oauthRegister).toHaveBeenCalledTimes(1);
    expect(authService.oauthRegister).toHaveBeenCalledWith(
      expect.any(FormData),
      'supabase-oauth-access-token-123',
    );
    expect(localStorage.getItem('@LicitaDoc:token')).toBe('app-session-jwt');
    expect(mockReloadContext).toHaveBeenCalledTimes(1);
    expect(mockNavigate).toHaveBeenCalledWith('/contract-sign', { replace: true });
  });

  it('mantém password e confirmPassword obrigatórios no fluxo tradicional sem sessão OAuth', async () => {
    vi.mocked(supabase.auth.getSession).mockResolvedValue({
      data: { session: null },
      error: null,
    });

    const { result } = renderHook(() => useRegisterWizard());
    const pdf = new File(['%PDF-1.4'], 'doc.pdf', { type: 'application/pdf' });

    act(() => {
      result.current.formMethods.setValue('cnpj', '11.222.333/0001-81');
      result.current.formMethods.setValue('legalName', 'Empresa Manual LTDA');
      result.current.formMethods.setValue('responsibleName', 'Joao Souza');
      result.current.formMethods.setValue('cpf', '529.982.247-25');
      result.current.formMethods.setValue('email', 'manual@example.com');
      result.current.updateFile('socialContract', pdf);
      result.current.updateFile('cnpjCard', pdf);
      result.current.updateFile('responsibleDoc', pdf);
    });

    const onInvalid = vi.fn();

    await act(async () => {
      await result.current.formMethods.handleSubmit(result.current.onSubmit, onInvalid)();
    });

    expect(authService.register).not.toHaveBeenCalled();
    expect(authService.oauthRegister).not.toHaveBeenCalled();
    expect(onInvalid).toHaveBeenCalledWith(
      expect.objectContaining({
        password: expect.anything(),
      }),
      undefined,
    );
  });
});
