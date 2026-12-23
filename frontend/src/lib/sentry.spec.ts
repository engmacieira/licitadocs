import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as Sentry from '@sentry/react';
import { initSentry, sanitizeSentryEvent } from './sentry';

vi.mock('@sentry/react', () => ({
  init: vi.fn(),
  browserTracingIntegration: vi.fn(() => ({ name: 'BrowserTracing' })),
  replayIntegration: vi.fn(() => ({ name: 'Replay' })),
}));

describe('initSentry', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('não inicializa quando MODE é test ou DSN está ausente/placeholder', () => {
    expect(
      initSentry({
        MODE: 'test',
        VITE_SENTRY_DSN: 'https://key@o123.ingest.sentry.io/456',
      }),
    ).toBe(false);

    expect(initSentry({ MODE: 'production', VITE_SENTRY_DSN: '' })).toBe(false);
    expect(
      initSentry({
        MODE: 'production',
        VITE_SENTRY_DSN: 'https://abc@yourserver.io/123',
      }),
    ).toBe(false);

    expect(Sentry.init).not.toHaveBeenCalled();
  });

  it('usa defaults conservadores em produção e propaga traces apenas para VITE_API_URL', () => {
    const initialized = initSentry({
      MODE: 'production',
      PROD: true,
      VITE_SENTRY_DSN: 'https://key@o123.ingest.sentry.io/456',
      VITE_SENTRY_ENV: 'prd',
      VITE_SENTRY_RELEASE: 'licitadocs-web@2.1.0',
      VITE_API_URL: 'https://api.licitadocs.com.br',
    });

    expect(initialized).toBe(true);
    expect(Sentry.init).toHaveBeenCalledTimes(1);

    const config = vi.mocked(Sentry.init).mock.calls[0][0];
    expect(config?.dsn).toBe('https://key@o123.ingest.sentry.io/456');
    expect(config?.environment).toBe('prd');
    expect(config?.release).toBe('licitadocs-web@2.1.0');
    expect(config?.tracesSampleRate).toBe(0.1);
    expect(config?.replaysSessionSampleRate).toBe(0.0);
    expect(config?.replaysOnErrorSampleRate).toBe(0.1);
    expect(config?.tracePropagationTargets).toEqual(['https://api.licitadocs.com.br']);
    expect(config?.sendDefaultPii).toBe(false);
  });

  it('não usa fallback de localhost em tracePropagationTargets quando VITE_API_URL não está definida', () => {
    const initialized = initSentry({
      MODE: 'development',
      PROD: false,
      VITE_SENTRY_DSN: 'https://key@o123.ingest.sentry.io/456',
    });

    expect(initialized).toBe(true);
    const config = vi.mocked(Sentry.init).mock.calls[0][0];
    expect(config?.environment).toBe('development');
    expect(config?.tracePropagationTargets).toEqual([]);
    expect(Sentry.replayIntegration).not.toHaveBeenCalled();
  });
});

describe('sanitizeSentryEvent', () => {
  it('remove headers sensíveis, tokens Bearer, CPF, CNPJ e PII do usuário', () => {
    const event: Sentry.ErrorEvent = {
      type: undefined,
      request: {
        headers: {
          Authorization: 'Bearer jwt.secret.token',
          Cookie: 'sid=abc',
          Accept: 'application/json',
        },
        data: {
          cpf: '123.456.789-01',
          cnpj: '12.345.678/0001-90',
          password: 'secret',
        },
      },
      user: {
        id: 'user-1',
        email: 'user@example.com',
        ip_address: '10.0.0.1',
      },
      exception: {
        values: [
          {
            value: 'Falha com Bearer xyz123 para CPF 123.456.789-01 e CNPJ 12.345.678/0001-90',
          },
        ],
      },
    };

    const sanitized = sanitizeSentryEvent(event);

    expect(sanitized.request?.headers?.Authorization).toBe('[Filtered]');
    expect(sanitized.request?.headers?.Cookie).toBe('[Filtered]');
    expect(sanitized.request?.headers?.Accept).toBe('application/json');
    expect((sanitized.request?.data as Record<string, unknown>).cpf).toBe('[Filtered]');
    expect((sanitized.request?.data as Record<string, unknown>).cnpj).toBe('[Filtered]');
    expect((sanitized.request?.data as Record<string, unknown>).password).toBe('[Filtered]');
    expect(sanitized.user).toEqual({ id: 'user-1' });
    expect(sanitized.exception?.values?.[0].value).not.toContain('xyz123');
    expect(sanitized.exception?.values?.[0].value).not.toContain('123.456.789-01');
    expect(sanitized.exception?.values?.[0].value).not.toContain('12.345.678/0001-90');
  });
});
