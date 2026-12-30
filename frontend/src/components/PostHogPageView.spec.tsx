import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PostHogPageView } from './PostHogPageView';
import * as posthogLib from '../lib/posthog';

describe('PostHogPageView', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('envia apenas origin + pathname sem vazar tokens da query string', () => {
    const trackSpy = vi.spyOn(posthogLib, 'trackEvent').mockImplementation(() => {});
    window.history.pushState({}, '', '/reset-password?token=super-secret-jwt');

    render(
      <MemoryRouter initialEntries={['/reset-password?token=super-secret-jwt']}>
        <PostHogPageView />
      </MemoryRouter>,
    );

    expect(trackSpy).toHaveBeenCalledWith('$pageview', {
      $current_url: `${window.location.origin}/reset-password`,
    });
  });
});
