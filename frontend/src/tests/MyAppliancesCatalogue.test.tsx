import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import MyAppliancesPage from '../pages/MyAppliancesPage';
import { STORAGE_KEY } from '../lib/applianceInventory';

// The page persists to localStorage, so every test starts from a clean store.
afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
});

it('lists the full catalogue and reports the tier split', () => {
  render(<MyAppliancesPage />);
  expect(screen.getByText(/50 appliances \(Basic: 30, Luxury: 20\)/)).toBeInTheDocument();
  expect(screen.getByText('Showing 50 of 50 appliances.')).toBeInTheDocument();
});

it('adds an appliance chosen from the catalogue without inventing values', () => {
  render(<MyAppliancesPage />);
  fireEvent.click(screen.getByRole('button', { name: 'Add Refrigerator to inventory' }));

  expect(screen.getByRole('heading', { name: 'Inventory (1)' })).toBeInTheDocument();

  // Scope to the inventory table: the filter dropdowns contain options with the same wording.
  const table = screen.getByRole('table');
  expect(within(table).getByText('Refrigerator')).toBeInTheDocument();
  expect(within(table).getByText('Kitchen')).toBeInTheDocument();
  expect(within(table).getByText('Basic')).toBeInTheDocument();
  // Rated power, quantity and notes were never entered, so they stay missing.
  expect(within(table).getAllByText('Not provided')).toHaveLength(3);
});

it('searches appliances by name', () => {
  render(<MyAppliancesPage />);
  fireEvent.change(screen.getByLabelText('Search appliances'), { target: { value: 'refrigerator' } });

  expect(screen.getByText('Showing 1 of 50 appliances.')).toBeInTheDocument();
});

it('filters by tier', () => {
  render(<MyAppliancesPage />);
  fireEvent.change(screen.getByLabelText('Filter by tier'), { target: { value: 'luxury' } });

  expect(screen.getByText('Showing 20 of 50 appliances.')).toBeInTheDocument();
});

it('filters by room across both tiers', () => {
  render(<MyAppliancesPage />);
  fireEvent.change(screen.getByLabelText('Filter by room'), { target: { value: 'Bathroom' } });

  // Bathroom holds 2 Basic and 1 Luxury appliance.
  expect(screen.getByText('Showing 3 of 50 appliances.')).toBeInTheDocument();
});

it('reports clearly when the search matches nothing', () => {
  render(<MyAppliancesPage />);
  fireEvent.change(screen.getByLabelText('Search appliances'), { target: { value: 'zzzz' } });

  expect(screen.getByText('Showing 0 of 50 appliances.')).toBeInTheDocument();
  expect(screen.getByText(/No appliance matches/i)).toBeInTheDocument();
});

it('computes an estimated daily kWh only once every input is present', () => {
  render(<MyAppliancesPage />);
  fireEvent.click(screen.getByRole('button', { name: 'Add Refrigerator to inventory' }));
  fireEvent.click(screen.getByRole('button', { name: 'Edit Refrigerator' }));

  fireEvent.change(screen.getByLabelText('Rated power in watts'), { target: { value: '1500' } });
  fireEvent.change(screen.getByLabelText('Quantity'), { target: { value: '2' } });
  fireEvent.change(screen.getByLabelText('Daily usage hours'), { target: { value: '3' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));

  // 1500 W x 2 x 3 h / 1000 = 9 kWh
  expect(screen.getByText('9.00 kWh')).toBeInTheDocument();
});

it('shows no estimate while the required inputs are still missing', () => {
  render(<MyAppliancesPage />);
  fireEvent.click(screen.getByRole('button', { name: 'Add Dishwasher to inventory' }));

  expect(screen.getByText(/Total estimated daily energy: not yet estimated/)).toBeInTheDocument();
  expect(screen.getAllByText('—').length).toBeGreaterThan(0);
});

it('keeps the inventory when the page is unmounted and mounted again', () => {
  const first = render(<MyAppliancesPage />);
  fireEvent.click(screen.getByRole('button', { name: 'Add Toaster to inventory' }));
  expect(screen.getByRole('heading', { name: 'Inventory (1)' })).toBeInTheDocument();
  first.unmount();

  expect(window.localStorage.getItem(STORAGE_KEY)).not.toBeNull();

  render(<MyAppliancesPage />);
  expect(screen.getByRole('heading', { name: 'Inventory (1)' })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Edit Toaster' })).toBeInTheDocument();
});

it('states plainly when the browser refuses to save', () => {
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
    throw new Error('storage blocked');
  });

  render(<MyAppliancesPage />);
  fireEvent.click(screen.getByRole('button', { name: 'Add Soundbar to inventory' }));

  expect(screen.getByRole('status')).toHaveTextContent(/not saved/i);
});

it('rejects an out-of-range daily usage instead of storing it', () => {
  render(<MyAppliancesPage />);
  fireEvent.change(screen.getByLabelText('Appliance name'), { target: { value: 'Heater' } });
  fireEvent.change(screen.getByLabelText('Daily usage hours'), { target: { value: '25' } });
  fireEvent.click(screen.getByRole('button', { name: 'Add appliance' }));

  // Either the browser or the page guard refuses it; the inventory must stay empty.
  expect(screen.getByRole('heading', { name: 'Inventory (0)' })).toBeInTheDocument();
});
