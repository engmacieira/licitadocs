import posthog from 'posthog-js';

export const DEFAULT_POSTHOG_HOST = 'https://us.i.posthog.com';

const URL_PROPERTY_KEYS = [
  '$current_url',
  '$referrer',
  '$initial_current_url',
  '$initial_referrer',
  '$session_entry_url',
  '$session_entry_referrer',
] as const;

/**
 * Remove query string e fragmento (hash) de URLs antes de enviá-las para analytics,
 * impedindo o vazamento de tokens de recuperação de senha ou verificação de e-mail.
 */
export function sanitizeUrlForAnalytics(rawUrl: string): string {
  const trimmed = rawUrl.trim();
  if (!trimmed) {
    return trimmed;
  }

  try {
    const parsed = new URL(trimmed);
    return `${parsed.origin}${parsed.pathname}`;
  } catch {
    return trimmed.split(/[?#]/, 1)[0];
  }
}

function sanitizeEventProperties(
  properties?: Record<string, unknown>,
): Record<string, unknown> | undefined {
  if (!properties) {
    return properties;
  }

  const sanitized: Record<string, unknown> = { ...properties };
  for (const key of URL_PROPERTY_KEYS) {
    const value = sanitized[key];
    if (typeof value === 'string') {
      sanitized[key] = sanitizeUrlForAnalytics(value);
    }
  }
  return sanitized;
}

export interface PostHogEnvConfig {
  MODE?: string;
  PROD?: boolean;
  VITE_POSTHOG_KEY?: string;
  VITE_POSTHOG_HOST?: string;
  VITE_POSTHOG_ENABLED?: string;
  VITE_PUBLIC_POSTHOG_KEY?: string;
  VITE_PUBLIC_POSTHOG_HOST?: string;
}

let isInitialized = false;

export function isPostHogInitialized(): boolean {
  return isInitialized;
}

export function resetPostHogStateForTests(): void {
  isInitialized = false;
}

export function initPostHog(env: PostHogEnvConfig = import.meta.env): boolean {
  const mode = (env.MODE ?? '').trim().toLowerCase();

  if (mode === 'test') {
    return false;
  }

  const isProd = Boolean(env.PROD) || mode === 'production';
  const explicitlyEnabled = (env.VITE_POSTHOG_ENABLED ?? '').trim().toLowerCase() === 'true';

  if (!isProd && !explicitlyEnabled) {
    return false;
  }

  const key = (env.VITE_POSTHOG_KEY ?? env.VITE_PUBLIC_POSTHOG_KEY ?? '').trim();
  if (!key) {
    return false;
  }

  const host =
    (env.VITE_POSTHOG_HOST ?? env.VITE_PUBLIC_POSTHOG_HOST ?? '').trim() ||
    DEFAULT_POSTHOG_HOST;

  posthog.init(key, {
    api_host: host,
    person_profiles: 'identified_only',
    // Pageviews são disparados explicitamente na SPA via <PostHogPageView />
    capture_pageview: false,
    capture_pageleave: true,
    disable_session_recording: true,
    autocapture: {
      element_allowlist: ['a', 'button'],
    },
    mask_all_text: true,
    mask_all_element_attributes: true,
    before_send: (event) => {
      if (!event) {
        return event;
      }
      if (event.properties) {
        event.properties = sanitizeEventProperties(event.properties) ?? event.properties;
      }
      const personEvent = event as typeof event & {
        $set?: Record<string, unknown>;
        $set_once?: Record<string, unknown>;
      };
      if (personEvent.$set) {
        personEvent.$set = sanitizeEventProperties(personEvent.$set) ?? personEvent.$set;
      }
      if (personEvent.$set_once) {
        personEvent.$set_once =
          sanitizeEventProperties(personEvent.$set_once) ?? personEvent.$set_once;
      }
      return event;
    },
  });

  isInitialized = true;
  return true;
}

export function trackEvent(
  eventName: string,
  properties?: Record<string, unknown>,
): void {
  if (!isInitialized || !eventName.trim()) {
    return;
  }

  posthog.capture(eventName, sanitizeEventProperties(properties));
}

export function identifyUser(
  userId: string,
  traits?: Record<string, unknown>,
): void {
  if (!isInitialized || !userId.trim()) {
    return;
  }

  posthog.identify(userId, traits);
}

export function resetPostHog(): void {
  if (!isInitialized) {
    return;
  }

  posthog.reset();
}

export { posthog };
