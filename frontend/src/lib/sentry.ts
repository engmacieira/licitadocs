import * as Sentry from '@sentry/react';

const REDACTED = '[Filtered]';

const SENSITIVE_HEADER_KEYS = new Set([
  'authorization',
  'proxy-authorization',
  'cookie',
  'set-cookie',
  'x-api-key',
  'x-supabase-auth',
]);

const SENSITIVE_FIELD_SUBSTRINGS = [
  'password',
  'passwd',
  'secret',
  'token',
  'api_key',
  'apikey',
  'authorization',
  'cookie',
  'cpf',
  'cnpj',
];

const BEARER_RE = /(Bearer\s+)[A-Za-z0-9\-._~+/]+=*/gi;
const CPF_FORMATTED_RE = /\b\d{3}\.\d{3}\.\d{3}-\d{2}\b/g;
const CNPJ_FORMATTED_RE = /\b\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2}\b/g;

export interface SentryEnvConfig {
  MODE?: string;
  PROD?: boolean;
  VITE_SENTRY_DSN?: string;
  VITE_SENTRY_ENV?: string;
  VITE_SENTRY_RELEASE?: string;
  VITE_API_URL?: string;
  VITE_SENTRY_TRACES_SAMPLE_RATE?: string;
  VITE_SENTRY_REPLAYS_SESSION_SAMPLE_RATE?: string;
  VITE_SENTRY_REPLAYS_ON_ERROR_SAMPLE_RATE?: string;
}

function isSensitiveKey(key: string): boolean {
  const lowered = key.trim().toLowerCase();
  if (SENSITIVE_HEADER_KEYS.has(lowered) || lowered === 'rg') {
    return true;
  }
  return SENSITIVE_FIELD_SUBSTRINGS.some((sub) => lowered.includes(sub));
}

function scrubString(value: string): string {
  return value
    .replace(BEARER_RE, `$1${REDACTED}`)
    .replace(CPF_FORMATTED_RE, REDACTED)
    .replace(CNPJ_FORMATTED_RE, REDACTED);
}

function scrubValue(value: unknown, depth = 0): unknown {
  if (depth > 8 || value === null || value === undefined) {
    return value;
  }
  if (typeof value === 'string') {
    return scrubString(value);
  }
  if (Array.isArray(value)) {
    return value.map((item) => scrubValue(item, depth + 1));
  }
  if (typeof value === 'object') {
    const result: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      result[k] = isSensitiveKey(k) ? REDACTED : scrubValue(v, depth + 1);
    }
    return result;
  }
  return value;
}

export function sanitizeSentryEvent(event: Sentry.ErrorEvent): Sentry.ErrorEvent {
  if (event.request) {
    if (event.request.cookies) {
      event.request.cookies = {};
    }
    if (event.request.headers) {
      const sanitizedHeaders: Record<string, string> = {};
      for (const [k, v] of Object.entries(event.request.headers)) {
        sanitizedHeaders[k] = SENSITIVE_HEADER_KEYS.has(k.trim().toLowerCase())
          ? REDACTED
          : scrubString(String(v));
      }
      event.request.headers = sanitizedHeaders;
    }
    if (event.request.data !== undefined) {
      event.request.data = scrubValue(event.request.data);
    }
    if (typeof event.request.query_string === 'string') {
      event.request.query_string = scrubString(event.request.query_string);
    }
  }

  if (event.user) {
    delete event.user.email;
    delete event.user.ip_address;
    delete event.user.username;
  }

  if (event.extra) {
    event.extra = scrubValue(event.extra) as Record<string, unknown>;
  }

  if (event.contexts) {
    event.contexts = scrubValue(event.contexts) as Sentry.Contexts;
  }

  if (event.breadcrumbs) {
    event.breadcrumbs = event.breadcrumbs.map((crumb) => ({
      ...crumb,
      message: crumb.message ? scrubString(crumb.message) : crumb.message,
      data: crumb.data ? (scrubValue(crumb.data) as Record<string, unknown>) : crumb.data,
    }));
  }

  if (event.exception?.values) {
    event.exception.values = event.exception.values.map((exc) => ({
      ...exc,
      value: exc.value ? scrubString(exc.value) : exc.value,
    }));
  }

  return event;
}

function parseSampleRate(raw: string | undefined, fallback: number): number {
  if (raw === undefined || raw.trim() === '') {
    return fallback;
  }
  const parsed = Number(raw);
  if (Number.isNaN(parsed)) {
    return fallback;
  }
  return Math.max(0, Math.min(1, parsed));
}

export function initSentry(env: SentryEnvConfig = import.meta.env): boolean {
  const mode = (env.MODE ?? '').trim().toLowerCase();
  const dsn = (env.VITE_SENTRY_DSN ?? '').trim();

  if (mode === 'test' || !dsn || dsn.toLowerCase().includes('yourserver.io')) {
    return false;
  }

  const isProd = Boolean(env.PROD) || mode === 'production';
  const environment = (env.VITE_SENTRY_ENV ?? '').trim() || env.MODE || 'development';
  const release = (env.VITE_SENTRY_RELEASE ?? '').trim() || undefined;

  const apiUrl = (env.VITE_API_URL ?? '').trim();
  const tracePropagationTargets: string[] = apiUrl ? [apiUrl] : [];

  const tracesSampleRate = parseSampleRate(
    env.VITE_SENTRY_TRACES_SAMPLE_RATE,
    isProd ? 0.1 : 0.2,
  );
  const replaysSessionSampleRate = parseSampleRate(
    env.VITE_SENTRY_REPLAYS_SESSION_SAMPLE_RATE,
    0.0,
  );
  const replaysOnErrorSampleRate = parseSampleRate(
    env.VITE_SENTRY_REPLAYS_ON_ERROR_SAMPLE_RATE,
    isProd ? 0.1 : 0.0,
  );

  const integrations =
    replaysSessionSampleRate > 0 || replaysOnErrorSampleRate > 0
      ? [
          Sentry.browserTracingIntegration(),
          Sentry.replayIntegration({
            maskAllText: true,
            blockAllMedia: true,
          }),
        ]
      : [Sentry.browserTracingIntegration()];

  Sentry.init({
    dsn,
    environment,
    release,
    integrations,
    tracesSampleRate,
    tracePropagationTargets,
    replaysSessionSampleRate,
    replaysOnErrorSampleRate,
    sendDefaultPii: false,
    beforeSend: (event) => sanitizeSentryEvent(event),
  });

  return true;
}
