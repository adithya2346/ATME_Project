import { render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import App from '../App';
import { api } from '../lib/api';

afterEach(() => { localStorage.clear(); vi.restoreAllMocks(); });

it('renders sign-in when stored credentials are corrupted', async () => {
  localStorage.setItem('energix_session', '{corrupt');
  vi.spyOn(api, 'dbHealth').mockRejectedValue(new Error('API unavailable'));
  vi.spyOn(api, 'historicalMetrics').mockRejectedValue(new Error('API unavailable'));
  render(<App />);
  expect(screen.getByRole('button', { name: 'Access Live Platform' })).toBeInTheDocument();
  expect(await screen.findByText('API unavailable')).toBeInTheDocument();
});
