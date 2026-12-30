import { beforeEach, describe, expect, it, vi } from 'vitest';
import posthog from 'posthog-js';
import {
  DEFAULT_POSTHOG_HOST,
  identifyUser,
  initPostHog,
  isPostHogInitialized,
  resetPostHog,
  resetPostHogStateForTests,
  sanitizeUrlForAnalytics,
  trackEvent,
} from './posthog';

vi.mock('posthog-js', () => ({
  default: {
    init: vi.fn(),
    capture: vi.fn(),
    identify: vi.fn(),
    reset: vi.fn(),
  },
}));

describe('posthog', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetPostHogStateForTests();
  });

  it('não inicializa quando MODE é test, mesmo com chave válida e opt-in', () => {
    const initialized = initPostHog({
      MODE: 'test',
      PROD: true,
      VITE_POSTHOG_KEY: 'phc_test_key_123',
      VITE_POSTHOG_ENABLED: 'true',
    });

    expect(initialized).toBe(false);
    expect(isPostHogInitialized()).toBe(false);
    expect(posthog.init).not.toHaveBeenCalled();
  });

  it('não inicializa fora de produção sem opt-in explícito', () => {
    const initialized = initPostHog({
      MODE: 'development',
      PROD: false,
      VITE_POSTHOG_KEY: 'phc_dev_key_123',
    });

    expect(initialized).toBe(false);
    expect(isPostHogInitialized()).toBe(false);
    expect(posthog.init).not.toHaveBeenCalled();
  });

  it('não inicializa quando VITE_POSTHOG_KEY está ausente ou vazia', () => {
    expect(
      initPostHog({
        MODE: 'production',
        PROD: true,
      }),
    ).toBe(false);

    expect(
      initPostHog({
        MODE: 'production',
        PROD: true,
        VITE_POSTHOG_KEY: '   ',
      }),
    ).toBe(false);

    expect(isPostHogInitialized()).toBe(false);
    expect(posthog.init).not.toHaveBeenCalled();
  });

  it('mantém trackEvent, identifyUser e resetPostHog como no-op seguro quando inativo', () => {
    trackEvent('signup_started', { plan: 'pro' });
    identifyUser('user-123', { role: 'client' });
    resetPostHog();

    expect(posthog.capture).not.toHaveBeenCalled();
    expect(posthog.identify).not.toHaveBeenCalled();
    expect(posthog.reset).not.toHaveBeenCalled();
  });

  it('inicializa com defaults conservadores em produção quando há chave válida', () => {
    const initialized = initPostHog({
      MODE: 'production',
      PROD: true,
      VITE_POSTHOG_KEY: 'phc_prod_key_123',
    });

    expect(initialized).toBe(true);
    expect(isPostHogInitialized()).toBe(true);
    expect(posthog.init).toHaveBeenCalledTimes(1);
    expect(posthog.init).toHaveBeenCalledWith('phc_prod_key_123', {
      api_host: DEFAULT_POSTHOG_HOST,
      person_profiles: 'identified_only',
      capture_pageview: false,
      capture_pageleave: true,
      disable_session_recording: true,
      autocapture: {
        element_allowlist: ['a', 'button'],
      },
      mask_all_text: true,
      mask_all_element_attributes: true,
      before_send: expect.any(Function),
    });

    trackEvent('document_uploaded', { source: 'vault' });
    identifyUser('user-42', { role: 'client' });
    resetPostHog();

    expect(posthog.capture).toHaveBeenCalledWith('document_uploaded', { source: 'vault' });
    expect(posthog.identify).toHaveBeenCalledWith('user-42', { role: 'client' });
    expect(posthog.reset).toHaveBeenCalledTimes(1);
  });

  it('permite host customizado e opt-in explícito fora de produção', () => {
    const initialized = initPostHog({
      MODE: 'development',
      PROD: false,
      VITE_POSTHOG_ENABLED: 'true',
      VITE_POSTHOG_KEY: 'phc_staging_key',
      VITE_POSTHOG_HOST: 'https://eu.i.posthog.com',
    });

    expect(initialized).toBe(true);
    expect(posthog.init).toHaveBeenCalledWith(
      'phc_staging_key',
      expect.objectContaining({
        api_host: 'https://eu.i.posthog.com',
      }),
    );
  });

  it('suporta fallback retrocompatível para VITE_PUBLIC_POSTHOG_KEY/HOST', () => {
    const initialized = initPostHog({
      MODE: 'production',
      PROD: true,
      VITE_PUBLIC_POSTHOG_KEY: 'phc_legacy_key',
      VITE_PUBLIC_POSTHOG_HOST: 'https://eu.i.posthog.com',
    });

    expect(initialized).toBe(true);
    expect(posthog.init).toHaveBeenCalledWith(
      'phc_legacy_key',
      expect.objectContaining({
        api_host: 'https://eu.i.posthog.com',
      }),
    );
  });

  it('remove query strings e fragmentos de URLs sensíveis em sanitizeUrlForAnalytics e before_send', () => {
    expect(
      sanitizeUrlForAnalytics('https://licitadocs.com.br/reset-password?token=eyJsecret#section'),
    ).toBe('https://licitadocs.com.br/reset-password');

    expect(
      sanitizeUrlForAnalytics('https://licitadocs.com.br/verify-email?token=verify_secret'),
    ).toBe('https://licitadocs.com.br/verify-email');

    initPostHog({
      MODE: 'production',
      PROD: true,
      VITE_POSTHOG_KEY: 'test-key',
    });

    const initOptions = vi.mocked(posthog.init).mock.calls[0][1] as {
      before_send?: (event: { event: string; properties?: Record<string, unknown> }) => {
        event: string;
        properties?: Record<string, unknown>;
      };
    };

    const sanitizedPageleave = initOptions.before_send?.({
      event: '$pageleave',
      properties: {
        $current_url: 'https://licitadocs.com.br/reset-password?token=secret_jwt',
        $referrer: 'https://licitadocs.com.br/verify-email?token=another_secret',
        $session_entry_url: 'https://licitadocs.com.br/reset-password?token=entry_secret_jwt',
        $session_entry_referrer: 'https://licitadocs.com.br/verify-email?token=entry_ref_secret',
      },
    });

    expect(sanitizedPageleave?.properties?.$current_url).toBe(
      'https://licitadocs.com.br/reset-password',
    );
    expect(sanitizedPageleave?.properties?.$referrer).toBe(
      'https://licitadocs.com.br/verify-email',
    );
    expect(sanitizedPageleave?.properties?.$session_entry_url).toBe(
      'https://licitadocs.com.br/reset-password',
    );
    expect(sanitizedPageleave?.properties?.$session_entry_referrer).toBe(
      'https://licitadocs.com.br/verify-email',
    );

    trackEvent('$pageview', {
      $current_url: 'https://licitadocs.com.br/reset-password?token=secret_jwt',
    });
    expect(posthog.capture).toHaveBeenCalledWith('$pageview', {
      $current_url: 'https://licitadocs.com.br/reset-password',
    });
  });

  it('sanitiza URLs sensíveis também em $set e $set_once no hook before_send', () => {
    initPostHog({
      MODE: 'production',
      PROD: true,
      VITE_POSTHOG_KEY: 'test-key',
    });

    interface MockPostHogEvent {
      event: string;
      properties?: Record<string, unknown>;
      $set?: Record<string, unknown>;
      $set_once?: Record<string, unknown>;
    }

    const initOptions = vi.mocked(posthog.init).mock.calls[0][1] as {
      before_send?: (event: MockPostHogEvent) => MockPostHogEvent;
    };

    const sanitizedEvent = initOptions.before_send?.({
      event: '$identify',
      properties: {
        $current_url: 'https://licitadocs.com.br/reset-password?token=prop_secret',
      },
      $set: {
        $current_url: 'https://licitadocs.com.br/verify-email?token=set_secret',
      },
      $set_once: {
        $initial_current_url: 'https://licitadocs.com.br/reset-password?token=initial_secret',
        $initial_referrer: 'https://licitadocs.com.br/verify-email?token=ref_secret',
      },
    });

    expect(sanitizedEvent?.properties?.$current_url).toBe(
      'https://licitadocs.com.br/reset-password',
    );
    expect(sanitizedEvent?.$set?.$current_url).toBe(
      'https://licitadocs.com.br/verify-email',
    );
    expect(sanitizedEvent?.$set_once?.$initial_current_url).toBe(
      'https://licitadocs.com.br/reset-password',
    );
    expect(sanitizedEvent?.$set_once?.$initial_referrer).toBe(
      'https://licitadocs.com.br/verify-email',
    );
  });
});
