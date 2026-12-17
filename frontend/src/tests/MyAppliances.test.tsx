import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import MyAppliancesPage from '../pages/MyAppliancesPage';

// The page persists its inventory to localStorage, so each test must start from a clean store
// to stay independent. Every assertion below is unchanged from the original suite.
afterEach(() => {
  window.localStorage.clear();
});

function addAppliance(fields: { name?: string; category?: string; watts?: string; quantity?: string; notes?: string }) {
  if (fields.name !== undefined) fireEvent.change(screen.getByLabelText('Appliance name'), { target: { value: fields.name } });
  if (fields.category !== undefined) fireEvent.change(screen.getByLabelText('Appliance category'), { target: { value: fields.category } });
  if (fields.watts !== undefined) fireEvent.change(screen.getByLabelText('Rated power in watts'), { target: { value: fields.watts } });
  if (fields.quantity !== undefined) fireEvent.change(screen.getByLabelText('Quantity'), { target: { value: fields.quantity } });
  if (fields.notes !== undefined) fireEvent.change(screen.getByLabelText('Notes'), { target: { value: fields.notes } });
  fireEvent.click(screen.getByRole('button', { name: 'Add appliance' }));
}

it('starts empty and states that nothing is pre-filled', () => {
  render(<MyAppliancesPage />);
  expect(screen.getByRole('heading', { name: 'Inventory (0)' })).toBeInTheDocument();
  expect(screen.getByText(/starts empty and is never pre-filled/i)).toBeInTheDocument();
});

it('adds an appliance and shows only the values that were entered', () => {
  render(<MyAppliancesPage />);
  addAppliance({ name: 'Kitchen fridge', category: 'Refrigeration', watts: '150', quantity: '1', notes: 'Garage unit' });

  expect(screen.getByRole('heading', { name: 'Inventory (1)' })).toBeInTheDocument();
  expect(screen.getByText('Kitchen fridge')).toBeInTheDocument();
  expect(screen.getByText('Refrigeration')).toBeInTheDocument();
  expect(screen.getByText('150')).toBeInTheDocument();
  expect(screen.getByText('1')).toBeInTheDocument();
  expect(screen.getByText('Garage unit')).toBeInTheDocument();
  expect(screen.queryByText('Not provided')).not.toBeInTheDocument();
});

it('keeps omitted fields missing and never substitutes zero', () => {
  render(<MyAppliancesPage />);
  addAppliance({ name: 'Table lamp' });

  // category, rated power, quantity and notes were left blank.
  expect(screen.getAllByText('Not provided')).toHaveLength(4);
  expect(screen.queryByText('0')).not.toBeInTheDocument();
  expect(screen.getByText('Table lamp')).toBeInTheDocument();
});

it('allows an entry with every field blank rather than inventing values', () => {
  render(<MyAppliancesPage />);
  fireEvent.click(screen.getByRole('button', { name: 'Add appliance' }));

  expect(screen.getByRole('heading', { name: 'Inventory (1)' })).toBeInTheDocument();
  expect(screen.getAllByText('Not provided')).toHaveLength(5);
});

it('lets the browser reject a quantity below one, leaving the inventory unchanged', () => {
  render(<MyAppliancesPage />);
  addAppliance({ name: 'Space heater', quantity: '0' });

  // The quantity field carries min="1", so interactive validation blocks the submit.
  expect(screen.getByRole('heading', { name: 'Inventory (0)' })).toBeInTheDocument();
  expect(screen.queryByText('Space heater')).not.toBeInTheDocument();
});

it('edits an existing appliance without adding a second entry', () => {
  render(<MyAppliancesPage />);
  addAppliance({ name: 'Washer', watts: '500' });

  fireEvent.click(screen.getByRole('button', { name: 'Edit Washer' }));
  expect(screen.getByRole('heading', { name: 'Edit appliance' })).toBeInTheDocument();

  fireEvent.change(screen.getByLabelText('Appliance name'), { target: { value: 'Washer (basement)' } });
  fireEvent.change(screen.getByLabelText('Rated power in watts'), { target: { value: '600' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));

  expect(screen.getByRole('heading', { name: 'Inventory (1)' })).toBeInTheDocument();
  expect(screen.getByText('Washer (basement)')).toBeInTheDocument();
  expect(screen.getByText('600')).toBeInTheDocument();
  expect(screen.queryByText('500')).not.toBeInTheDocument();
});

it('removes an appliance', () => {
  render(<MyAppliancesPage />);
  addAppliance({ name: 'Dryer' });

  fireEvent.click(screen.getByRole('button', { name: 'Remove Dryer' }));

  expect(screen.getByRole('heading', { name: 'Inventory (0)' })).toBeInTheDocument();
  expect(screen.queryByText('Dryer')).not.toBeInTheDocument();
});
