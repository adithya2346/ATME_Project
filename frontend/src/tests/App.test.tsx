import { render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import App from '../App';
import { api } from '../lib/api';

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.restoreAllMocks();
});

it('scrubs legacy localStorage credentials and renders sign-in when server session is absent', async () => {
  localStorage.setItem('energix_session', JSON.stringify({ token: 'legacy-token', user: { id: 'u1' } }));
  vi.spyOn(api, 'me').mockRejectedValue(new Error('Unauthorized'));
  vi.spyOn(api, 'dbHealth').mockRejectedValue(new Error('API unavailable'));
  vi.spyOn(api, 'historicalMetrics').mockRejectedValue(new Error('API unavailable'));
  render(<App />);
  expect(await screen.findByRole('button', { name: 'Access Live Platform' })).toBeInTheDocument();
  expect(localStorage.getItem('energix_session')).toBeNull();
  expect(await screen.findByText('API unavailable')).toBeInTheDocument();
});
