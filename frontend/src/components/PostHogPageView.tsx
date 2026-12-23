import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { trackEvent } from '../lib/posthog';

export function PostHogPageView() {
  const location = useLocation();

  useEffect(() => {
    trackEvent('$pageview', { $current_url: window.location.href });
  }, [location.pathname, location.search]);

  return null;
}
