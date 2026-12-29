/**
 * Smoke Test de Variáveis de Ambiente do Frontend (Vercel Build Gate) — LicitaDocs.
 *
 * Executado automaticamente antes do build (`npm run build`).
 * - Na Vercel (`VERCEL=1`), valida todas as variáveis `VITE_*` configuradas no projeto,
 *   testa `GET /` na API do Render (`VITE_API_URL`), testa Supabase Auth público,
 *   Sentry, PostHog e bloqueia vazamento de segredos de backend para a Vercel.
 * - Qualquer `FAIL` ou `WARN` encerra o processo com exit code 1, impedindo o deploy na Vercel.
 * - Fora da Vercel (ex.: CI de PR ou build local), é pulado salvo se passado `--enforce`.
 *
 * Uso local (simulando Vercel):
 *   doppler run -c prd -- npm --prefix frontend run smoke:env -- --enforce
 */

import net from 'node:net';
import process from 'node:process';

const args = new Set(process.argv.slice(2));
const ENFORCE = args.has('--enforce') || process.env.FRONTEND_SMOKE_TEST === 'true';
const IS_VERCEL = process.env.VERCEL === '1' || process.env.VERCEL === 'true';
const VERCEL_ENV = (process.env.VERCEL_ENV || (ENFORCE ? 'production' : 'development')).toLowerCase();
const IS_PROD_BUILD = VERCEL_ENV === 'production';
const AS_JSON = args.has('--json');

const BACKEND_ONLY_SECRETS = [
  'REDIS_URL',
  'DATABASE_URL',
  'SUPABASE_KEY',
  'SUPABASE_JWT_SECRET',
  'SECRET_KEY',
  'SMTP_PASSWORD',
  'GOOGLE_API_KEY',
];

const PLACEHOLDER_PATTERNS = [
  'seu-projeto.supabase.co',
  'sua-supabase-',
  'phc_sua_chave',
  'yourserver.io',
  'seudominio.com.br',
];

function env(name) {
  return (process.env[name] || '').trim();
}

function looksLikePlaceholder(value) {
  const lowered = value.trim().toLowerCase();
  return PLACEHOLDER_PATTERNS.some((p) => lowered.includes(p));
}

function safeHost(rawUrl) {
  try {
    const u = new URL(rawUrl);
    return `${u.protocol}//${u.host}`;
  } catch {
    return '(url inválida)';
  }
}

function checkTcp(host, port, timeoutMs = 8000) {
  return new Promise((resolve, reject) => {
    const socket = net.createConnection({ host, port });
    const timer = setTimeout(() => {
      socket.destroy();
      reject(new Error(`Timeout após ${timeoutMs}ms`));
    }, timeoutMs);

    socket.once('connect', () => {
      clearTimeout(timer);
      socket.end();
      resolve();
    });

    socket.once('error', (err) => {
      clearTimeout(timer);
      reject(err);
    });
  });
}

async function fetchWithRetry(url, options = {}, { retries = 2, delayMs = 3000, timeoutMs = 10000 } = {}) {
  let lastError = null;
  for (let attempt = 1; attempt <= retries; attempt += 1) {
    try {
      const resp = await fetch(url, {
        ...options,
        signal: AbortSignal.timeout(timeoutMs),
      });
      if (resp.ok || attempt === retries) {
        return resp;
      }
      lastError = new Error(`HTTP ${resp.status}`);
    } catch (err) {
      lastError = err;
      if (attempt === retries) {
        throw lastError;
      }
    }
    await new Promise((r) => setTimeout(r, delayMs));
  }
  throw lastError;
}

async function checkIsolation() {
  if (!IS_VERCEL) {
    return {
      service: 'isolation',
      status: 'SKIP',
      summary: 'Verificação de vazamento de segredos backend (ativa apenas na Vercel)',
      env_vars: {},
      details: [],
    };
  }

  const leaked = BACKEND_ONLY_SECRETS.filter((name) => Boolean(env(name)));
  if (leaked.length > 0) {
    return {
      service: 'isolation',
      status: 'FAIL',
      summary: `Segredo(s) de backend detectados na Vercel (${leaked.length})`,
      env_vars: Object.fromEntries(leaked.map((k) => [k, 'FAIL'])),
      details: ['Remova segredos de backend da Vercel (devem existir apenas no Render/Doppler).'],
    };
  }

  return {
    service: 'isolation',
    status: 'OK',
    summary: 'Nenhum segredo de backend vazado na Vercel',
    env_vars: {},
    details: [],
  };
}

async function checkApiHealth() {
  const start = Date.now();
  const apiUrl = env('VITE_API_URL');
  const envVars = { VITE_API_URL: apiUrl ? 'FAIL' : 'UNSET' };

  if (!apiUrl) {
    return {
      service: 'api',
      status: 'FAIL',
      summary: 'VITE_API_URL não configurada na Vercel',
      latency_ms: Date.now() - start,
      env_vars: { VITE_API_URL: 'FAIL' },
      details: ['Defina VITE_API_URL apontando para a API no Render (ex.: https://licitadocs-api.onrender.com).'],
    };
  }

  let parsed;
  try {
    parsed = new URL(apiUrl);
  } catch {
    return {
      service: 'api',
      status: 'FAIL',
      summary: 'VITE_API_URL em formato inválido',
      latency_ms: Date.now() - start,
      env_vars: envVars,
      details: [],
    };
  }

  if (IS_PROD_BUILD && (parsed.protocol !== 'https:' || parsed.hostname === 'localhost' || parsed.hostname === '127.0.0.1')) {
    return {
      service: 'api',
      status: 'FAIL',
      summary: `VITE_API_URL inválida para produção (${safeHost(apiUrl)})`,
      latency_ms: Date.now() - start,
      env_vars: envVars,
      details: ['Produção exige HTTPS público (sem localhost/127.0.0.1).'],
    };
  }

  const healthUrl = `${apiUrl.replace(/\/+$/, '')}/`;
  try {
    const resp = await fetchWithRetry(healthUrl, { method: 'GET' }, { retries: 2, delayMs: 3000, timeoutMs: 10000 });
    if (resp.ok) {
      return {
        service: 'api',
        status: 'OK',
        summary: `Backend API acessível via GET / (${safeHost(apiUrl)}, HTTP ${resp.status})`,
        latency_ms: Date.now() - start,
        env_vars: { VITE_API_URL: 'OK' },
        details: [],
      };
    }
    return {
      service: 'api',
      status: 'FAIL',
      summary: `Backend API retornou HTTP ${resp.status} em GET / (${safeHost(apiUrl)})`,
      latency_ms: Date.now() - start,
      env_vars: { VITE_API_URL: 'FAIL' },
      details: [],
    };
  } catch (err) {
    return {
      service: 'api',
      status: 'FAIL',
      summary: `Falha ao contatar Backend API em GET / (${safeHost(apiUrl)})`,
      latency_ms: Date.now() - start,
      env_vars: { VITE_API_URL: 'FAIL' },
      details: [err instanceof Error ? err.message : String(err)],
    };
  }
}

async function checkSupabaseFrontend() {
  const start = Date.now();
  const url = env('VITE_SUPABASE_URL');
  const anonKey = env('VITE_SUPABASE_ANON_KEY');
  const envVars = {
    VITE_SUPABASE_URL: url ? 'SET' : 'FAIL',
    VITE_SUPABASE_ANON_KEY: anonKey ? 'SET' : 'FAIL',
  };

  if (!url || !anonKey) {
    return {
      service: 'supabase',
      status: 'FAIL',
      summary: 'VITE_SUPABASE_URL ou VITE_SUPABASE_ANON_KEY ausente',
      latency_ms: Date.now() - start,
      env_vars: envVars,
      details: [],
    };
  }

  if (looksLikePlaceholder(url) || looksLikePlaceholder(anonKey)) {
    return {
      service: 'supabase',
      status: 'FAIL',
      summary: 'Placeholder detectado em VITE_SUPABASE_URL/VITE_SUPABASE_ANON_KEY',
      latency_ms: Date.now() - start,
      env_vars: { VITE_SUPABASE_URL: 'FAIL', VITE_SUPABASE_ANON_KEY: 'FAIL' },
      details: [],
    };
  }

  const healthUrl = `${url.replace(/\/+$/, '')}/auth/v1/health`;
  try {
    const resp = await fetchWithRetry(
      healthUrl,
      { method: 'GET', headers: { apikey: anonKey } },
      { retries: 2, delayMs: 2000, timeoutMs: 8000 },
    );
    if (resp.ok) {
      return {
        service: 'supabase',
        status: 'OK',
        summary: `Supabase Auth público OK (${safeHost(url)}, HTTP ${resp.status})`,
        latency_ms: Date.now() - start,
        env_vars: { VITE_SUPABASE_URL: 'OK', VITE_SUPABASE_ANON_KEY: 'OK' },
        details: [],
      };
    }
    return {
      service: 'supabase',
      status: 'FAIL',
      summary: `Supabase Auth público retornou HTTP ${resp.status} (${safeHost(url)})`,
      latency_ms: Date.now() - start,
      env_vars: { VITE_SUPABASE_URL: 'FAIL', VITE_SUPABASE_ANON_KEY: 'FAIL' },
      details: [],
    };
  } catch (err) {
    return {
      service: 'supabase',
      status: 'FAIL',
      summary: `Falha ao contatar Supabase Auth público (${safeHost(url)})`,
      latency_ms: Date.now() - start,
      env_vars: { VITE_SUPABASE_URL: 'FAIL', VITE_SUPABASE_ANON_KEY: 'FAIL' },
      details: [err instanceof Error ? err.message : String(err)],
    };
  }
}

async function checkSentryFrontend() {
  const start = Date.now();
  const dsn = env('VITE_SENTRY_DSN');
  if (!dsn) {
    return {
      service: 'sentry',
      status: IS_PROD_BUILD ? 'WARN' : 'SKIP',
      summary: 'VITE_SENTRY_DSN não configurada',
      latency_ms: Date.now() - start,
      env_vars: { VITE_SENTRY_DSN: IS_PROD_BUILD ? 'WARN' : 'UNSET' },
      details: IS_PROD_BUILD ? ['Recomendada/obrigatória em produção na Vercel.'] : [],
    };
  }

  if (dsn.toLowerCase().includes('yourserver.io')) {
    return {
      service: 'sentry',
      status: 'FAIL',
      summary: 'Placeholder detectado em VITE_SENTRY_DSN (yourserver.io)',
      latency_ms: Date.now() - start,
      env_vars: { VITE_SENTRY_DSN: 'FAIL' },
      details: ['initSentry() ignora DSNs contendo yourserver.io.'],
    };
  }

  try {
    const parsed = new URL(dsn);
    if (
      (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') ||
      !parsed.username ||
      !parsed.hostname ||
      !parsed.pathname.replace(/^\/+/, '')
    ) {
      throw new Error('DSN inválida (esperado http(s)://<key>@<host>/<project_id>)');
    }
    const port = Number(parsed.port) || (parsed.protocol === 'https:' ? 443 : 80);
    await checkTcp(parsed.hostname, port, 8000);
    return {
      service: 'sentry',
      status: 'OK',
      summary: `VITE_SENTRY_DSN válida e host alcançável (${parsed.hostname}:${port})`,
      latency_ms: Date.now() - start,
      env_vars: { VITE_SENTRY_DSN: 'OK' },
      details: [],
    };
  } catch (err) {
    return {
      service: 'sentry',
      status: 'FAIL',
      summary: 'VITE_SENTRY_DSN inválida ou host inacessível',
      latency_ms: Date.now() - start,
      env_vars: { VITE_SENTRY_DSN: 'FAIL' },
      details: [err instanceof Error ? err.message : String(err)],
    };
  }
}

async function checkPostHogFrontend() {
  const start = Date.now();
  const key = (process.env.VITE_POSTHOG_KEY ?? process.env.VITE_PUBLIC_POSTHOG_KEY ?? '').trim();
  const host =
    (process.env.VITE_POSTHOG_HOST ?? process.env.VITE_PUBLIC_POSTHOG_HOST ?? '').trim() ||
    'https://us.i.posthog.com';

  if (!key) {
    return {
      service: 'posthog',
      status: IS_PROD_BUILD ? 'WARN' : 'SKIP',
      summary: 'VITE_POSTHOG_KEY não configurada',
      latency_ms: Date.now() - start,
      env_vars: {
        VITE_POSTHOG_KEY: IS_PROD_BUILD ? 'WARN' : 'UNSET',
        VITE_POSTHOG_HOST: env('VITE_POSTHOG_HOST') ? 'SET' : 'DEFAULT',
      },
      details: IS_PROD_BUILD ? ['Telemetria de produto esperada em produção na Vercel.'] : [],
    };
  }

  if (looksLikePlaceholder(key)) {
    return {
      service: 'posthog',
      status: 'FAIL',
      summary: 'Placeholder detectado em VITE_POSTHOG_KEY',
      latency_ms: Date.now() - start,
      env_vars: { VITE_POSTHOG_KEY: 'FAIL', VITE_POSTHOG_HOST: 'SET' },
      details: [],
    };
  }

  try {
    const parsed = new URL(host);
    const port = Number(parsed.port) || (parsed.protocol === 'https:' ? 443 : 80);
    await checkTcp(parsed.hostname, port, 8000);
    return {
      service: 'posthog',
      status: 'OK',
      summary: `PostHog configurado e host alcançável (${parsed.hostname}:${port})`,
      latency_ms: Date.now() - start,
      env_vars: { VITE_POSTHOG_KEY: 'OK', VITE_POSTHOG_HOST: 'OK' },
      details: [],
    };
  } catch (err) {
    return {
      service: 'posthog',
      status: 'FAIL',
      summary: `Host do PostHog inacessível (${safeHost(host)})`,
      latency_ms: Date.now() - start,
      env_vars: { VITE_POSTHOG_KEY: 'SET', VITE_POSTHOG_HOST: 'FAIL' },
      details: [err instanceof Error ? err.message : String(err)],
    };
  }
}

const ICONS = {
  OK: '✅ OK  ',
  WARN: '⚠️ WARN',
  SKIP: '⏭️ SKIP',
  FAIL: '❌ FAIL',
};

async function main() {
  if (!IS_VERCEL && !ENFORCE) {
    if (AS_JSON) {
      console.log(
        JSON.stringify(
          {
            vercel: IS_VERCEL,
            vercel_env: VERCEL_ENV,
            ok: true,
            skipped: true,
            reason: 'Fora da Vercel — gate de rede pulado (use --enforce para validar localmente).',
            summary: { OK: 0, WARN: 0, SKIP: 0, FAIL: 0 },
            results: [],
          },
          null,
          2,
        ),
      );
      process.exit(0);
    }
    console.log('⏭️ [FRONTEND_SMOKE] Fora da Vercel — pulando gate de rede (use --enforce para validar localmente).');
    process.exit(0);
  }

  const results = [
    await checkIsolation(),
    await checkApiHealth(),
    await checkSupabaseFrontend(),
    await checkSentryFrontend(),
    await checkPostHogFrontend(),
  ];

  const counts = {
    OK: results.filter((r) => r.status === 'OK').length,
    WARN: results.filter((r) => r.status === 'WARN').length,
    SKIP: results.filter((r) => r.status === 'SKIP').length,
    FAIL: results.filter((r) => r.status === 'FAIL').length,
  };

  const hasFailure = counts.FAIL > 0 || counts.WARN > 0;

  if (AS_JSON) {
    console.log(
      JSON.stringify(
        {
          vercel: IS_VERCEL,
          vercel_env: VERCEL_ENV,
          ok: !hasFailure,
          summary: counts,
          results,
        },
        null,
        2,
      ),
    );
    process.exit(hasFailure ? 1 : 0);
  }

  console.log('\n🧪 LicitaDocs Frontend — Smoke Test de Ambiente (Vercel Gate)');
  console.log('='.repeat(80));
  console.log(`Contexto: ${IS_VERCEL ? 'Vercel' : 'Local (--enforce)'} | VERCEL_ENV=${VERCEL_ENV}`);
  console.log('-'.repeat(80));
  for (const res of results) {
    const latency = res.latency_ms != null ? ` [${res.latency_ms}ms]` : '';
    console.log(`${ICONS[res.status]} | ${res.service.padEnd(10)} | ${res.summary}${latency}`);
    const varsEntries = Object.entries(res.env_vars || {});
    if (varsEntries.length > 0) {
      const varsStr = varsEntries.map(([k, v]) => `${k}=${v}`).join(' | ');
      const branch = res.details.length > 0 ? '├─' : '└─';
      console.log(`        | ${''.padEnd(10)} | ${branch} vars: ${varsStr}`);
    }
    res.details.forEach((detail, idx) => {
      const branch = idx === res.details.length - 1 ? '└─' : '├─';
      console.log(`        | ${''.padEnd(10)} | ${branch} ${detail}`);
    });
  }
  console.log('-'.repeat(80));
  console.log(`Resumo: ${counts.OK} OK | ${counts.WARN} WARN | ${counts.SKIP} SKIP | ${counts.FAIL} FAIL`);
  console.log('='.repeat(80));

  if (hasFailure) {
    console.error('❌ Build bloqueado pelo smoke test de ambiente do Frontend.');
    process.exit(1);
  }
}

main().catch((err) => {
  console.error('❌ Erro inesperado no smoke test do Frontend:', err);
  process.exit(1);
});
