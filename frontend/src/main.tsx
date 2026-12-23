import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import * as Sentry from "@sentry/react";
import { initPostHog } from './lib/posthog';
import App from './App.tsx';
import './index.css';
import './App.css';

initPostHog();

/**
 * INICIALIZAÇÃO DO SENTRY
 * Só inicializa se VITE_SENTRY_DSN estiver definida no ambiente.
 */
const sentryDsn = import.meta.env.VITE_SENTRY_DSN;
if (sentryDsn) {
  const apiUrl = import.meta.env.VITE_API_URL;
  const tracePropagationTargets: (string | RegExp)[] = [];
  if (apiUrl) {
    tracePropagationTargets.push(apiUrl);
  } else if (import.meta.env.DEV) {
    tracePropagationTargets.push('http://127.0.0.1:8000', 'http://localhost:8000');
  }

  Sentry.init({
    dsn: sentryDsn,
    environment: import.meta.env.MODE,
    integrations: [
      Sentry.browserTracingIntegration(),
      Sentry.replayIntegration(),
    ],
    // Performance Tracing
    tracesSampleRate: import.meta.env.PROD ? 0.2 : 1.0,
    tracePropagationTargets,

    // Session Replay (Gravação da tela na hora do erro)
    replaysSessionSampleRate: 0.1,
    replaysOnErrorSampleRate: 1.0,
  });
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);