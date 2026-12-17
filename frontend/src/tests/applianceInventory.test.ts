import { afterEach, describe, expect, it } from 'vitest';
import {
  STORAGE_KEY,
  dailyEnergyKwh,
  energyByRoom,
  loadInventory,
  parseQuantityInput,
  parseRatedPowerInput,
  parseUsageHoursInput,
  saveInventory,
  totalDailyEnergyKwh,
  type InventoryItem,
} from '../lib/applianceInventory';

function makeItem(overrides: Partial<InventoryItem> = {}): InventoryItem {
  return {
    id: 'entry-1',
    name: 'Refrigerator',
    category: 'Kitchen',
    tier: 'basic',
    catalog_id: 'refrigerator',
    rated_power_w: null,
    quantity: null,
    usage_hours: null,
    notes: null,
    ...overrides,
  };
}

afterEach(() => {
  window.localStorage.clear();
});

describe('daily energy estimation', () => {
  it('applies rated power x quantity x usage hours / 1000', () => {
    expect(dailyEnergyKwh({ rated_power_w: 1500, quantity: 2, usage_hours: 3 })).toBe(9);
    expect(dailyEnergyKwh({ rated_power_w: 100, quantity: 1, usage_hours: 5 })).toBe(0.5);
  });

  it('returns null when any required input is missing', () => {
    expect(dailyEnergyKwh({ rated_power_w: null, quantity: 2, usage_hours: 3 })).toBeNull();
    expect(dailyEnergyKwh({ rated_power_w: 1500, quantity: null, usage_hours: 3 })).toBeNull();
    expect(dailyEnergyKwh({ rated_power_w: 1500, quantity: 2, usage_hours: null })).toBeNull();
    expect(dailyEnergyKwh({ rated_power_w: null, quantity: null, usage_hours: null })).toBeNull();
  });

  it('treats zero usage as a real zero, not as missing', () => {
    expect(dailyEnergyKwh({ rated_power_w: 1500, quantity: 1, usage_hours: 0 })).toBe(0);
  });

  it('rejects non-finite values instead of producing NaN', () => {
    expect(dailyEnergyKwh({ rated_power_w: NaN, quantity: 1, usage_hours: 1 })).toBeNull();
    expect(dailyEnergyKwh({ rated_power_w: 100, quantity: Infinity, usage_hours: 1 })).toBeNull();
  });
});

describe('input validation', () => {
  it('accepts whole quantities of at least one', () => {
    expect(parseQuantityInput('3')).toBe(3);
    expect(parseQuantityInput(' 1 ')).toBe(1);
  });

  it('rejects zero, negative and fractional quantities', () => {
    expect(parseQuantityInput('0')).toBeNaN();
    expect(parseQuantityInput('-2')).toBeNaN();
    expect(parseQuantityInput('1.5')).toBeNaN();
    expect(parseQuantityInput('abc')).toBeNaN();
  });

  it('treats a blank quantity as missing', () => {
    expect(parseQuantityInput('')).toBeNull();
    expect(parseQuantityInput('   ')).toBeNull();
  });

  it('accepts usage hours above zero and up to 24', () => {
    expect(parseUsageHoursInput('0.5')).toBe(0.5);
    expect(parseUsageHoursInput('24')).toBe(24);
  });

  it('rejects zero, negative and above-24 usage hours', () => {
    expect(parseUsageHoursInput('0')).toBeNaN();
    expect(parseUsageHoursInput('-1')).toBeNaN();
    expect(parseUsageHoursInput('25')).toBeNaN();
    expect(parseUsageHoursInput('nope')).toBeNaN();
  });

  it('treats blank usage hours as missing', () => {
    expect(parseUsageHoursInput('')).toBeNull();
  });

  it('accepts non-negative rated power and treats blank as missing', () => {
    expect(parseRatedPowerInput('1500')).toBe(1500);
    expect(parseRatedPowerInput('0')).toBe(0);
    expect(parseRatedPowerInput('')).toBeNull();
    expect(parseRatedPowerInput('-5')).toBeNaN();
  });
});

describe('versioned local persistence', () => {
  it('round-trips an inventory through storage', () => {
    const items = [makeItem({ id: 'a', quantity: 2, rated_power_w: 1500, usage_hours: 3 })];
    expect(saveInventory(items)).toBe(true);
    expect(loadInventory()).toEqual(items);
  });

  it('uses a versioned storage key', () => {
    saveInventory([makeItem()]);
    expect(STORAGE_KEY).toBe('energix_my_appliances_v1');
    expect(window.localStorage.getItem(STORAGE_KEY)).not.toBeNull();
  });

  it('returns an empty list when nothing is stored', () => {
    expect(loadInventory()).toEqual([]);
  });

  it('recovers from malformed JSON', () => {
    window.localStorage.setItem(STORAGE_KEY, '{not valid json');
    expect(loadInventory()).toEqual([]);
  });

  it('recovers when the stored payload is not an array', () => {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ nope: true }));
    expect(loadInventory()).toEqual([]);
  });

  it('drops invalid entries while keeping valid ones', () => {
    window.localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify([{ id: '' }, null, 42, makeItem({ id: 'kept' })]),
    );
    const loaded = loadInventory();
    expect(loaded).toHaveLength(1);
    expect(loaded[0].id).toBe('kept');
  });

  it('keeps missing values as null rather than zero', () => {
    const items = [makeItem()];
    saveInventory(items);
    const loaded = loadInventory()[0];
    expect(loaded.rated_power_w).toBeNull();
    expect(loaded.quantity).toBeNull();
    expect(loaded.usage_hours).toBeNull();
    expect(loaded.notes).toBeNull();
  });

  it('reports failure when storage is unavailable, without throwing', () => {
    const broken = {
      getItem() {
        throw new Error('storage disabled');
      },
      setItem() {
        throw new Error('storage disabled');
      },
      removeItem() {
        throw new Error('storage disabled');
      },
      clear() {
        throw new Error('storage disabled');
      },
      key() {
        return null;
      },
      length: 0,
    } as unknown as Storage;

    expect(saveInventory([makeItem()], broken)).toBe(false);
    expect(loadInventory(broken)).toEqual([]);
  });

  it('survives a remount by reading the persisted list again', () => {
    saveInventory([makeItem({ id: 'persisted', name: 'Toaster' })]);
    // Simulates the component unmounting and remounting: state is gone, storage is not.
    expect(loadInventory()[0].name).toBe('Toaster');
  });
});

describe('inventory summaries', () => {
  it('totals only entries with a complete set of inputs', () => {
    const items = [
      makeItem({ id: 'a', rated_power_w: 1000, quantity: 1, usage_hours: 2 }), // 2 kWh
      makeItem({ id: 'b', rated_power_w: 500, quantity: 2, usage_hours: 1 }), // 1 kWh
      makeItem({ id: 'c' }), // incomplete
    ];
    expect(totalDailyEnergyKwh(items)).toBe(3);
  });

  it('returns null when no entry can be estimated', () => {
    expect(totalDailyEnergyKwh([makeItem()])).toBeNull();
    expect(totalDailyEnergyKwh([])).toBeNull();
  });

  it('groups counts and energy by room', () => {
    const items = [
      makeItem({ id: 'a', category: 'Kitchen', rated_power_w: 1000, quantity: 1, usage_hours: 1 }),
      makeItem({ id: 'b', category: 'Kitchen' }),
      makeItem({ id: 'c', category: 'Bathroom', rated_power_w: 2000, quantity: 1, usage_hours: 1 }),
    ];
    expect(energyByRoom(items)).toEqual([
      { room: 'Bathroom', kwh: 2, count: 1 },
      { room: 'Kitchen', kwh: 1, count: 2 },
    ]);
  });

  it('groups entries without a room under Unassigned', () => {
    expect(energyByRoom([makeItem({ category: null })])).toEqual([
      { room: 'Unassigned', kwh: 0, count: 1 },
    ]);
  });
});
