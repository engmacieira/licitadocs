import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { sanitizeUrlForAnalytics, trackEvent } from '../lib/posthog';

export function PostHogPageView() {
  const location = useLocation();

  useEffect(() => {
    trackEvent('$pageview', {
      $current_url: sanitizeUrlForAnalytics(window.location.href),
    });
  }, [location.pathname]);

  return null;
}
