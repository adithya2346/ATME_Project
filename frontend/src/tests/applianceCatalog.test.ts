import { describe, expect, it } from 'vitest';
import {
  BASIC_COUNT,
  CATALOG,
  LUXURY_COUNT,
  ROOMS,
  ROOM_NAMES,
  TIER_LABELS,
  findCatalogEntry,
} from '../lib/applianceCatalog';

/** Exact Basic appliance names, in catalogue order, per the feature specification. */
const EXPECTED_BASIC = [
  'Refrigerator',
  'Mixer Grinder',
  'Water Purifier (RO)',
  'Electric Rice Cooker',
  'Induction Cooktop',
  'Electric Kettle',
  'Toaster',
  'Wet Grinder',
  'Television',
  'Ceiling Fan',
  'Wi-Fi Router',
  'Set-Top Box',
  'Bedside Lamp',
  'Digital Alarm Clock',
  'Mobile Charger',
  'Emergency Light',
  'Laptop',
  'Desktop Computer',
  'Computer Monitor',
  'Printer',
  'UPS',
  'Headphones',
  'Electric Water Heater (Geyser)',
  'Exhaust Fan',
  'Washing Machine',
  'Water Pump Motor',
  'Electric Doorbell',
  'Home Inverter',
  'Extension Board',
  'Voltage Stabilizer',
];

/** Exact Luxury appliance names, in catalogue order, per the feature specification. */
const EXPECTED_LUXURY = [
  'Dishwasher',
  'Microwave Oven',
  'Built-in Electric Oven',
  'Automatic Coffee Machine',
  'Smart Cooking Hob',
  'Home Theatre System',
  'Soundbar',
  'Gaming Console',
  'Projector with Projection Screen',
  'Air Purifier',
  'Smart Home Automation Hub',
  'Air Conditioner',
  'Smart Curtains',
  'Smart Mirror',
  'Smart Lighting Control System',
  '3D Printer',
  'Network Attached Storage (NAS)',
  'Professional Video Conferencing System',
  'Smart Toilet',
  'Digital Door Lock',
];

const basicEntries = CATALOG.filter((entry) => entry.tier === 'basic');
const luxuryEntries = CATALOG.filter((entry) => entry.tier === 'luxury');

function countByRoom(entries: typeof CATALOG, room: string): number {
  return entries.filter((entry) => entry.room === room).length;
}

describe('appliance catalogue integrity', () => {
  it('contains exactly 50 appliances', () => {
    expect(CATALOG).toHaveLength(50);
  });

  it('splits into exactly 30 Basic and 20 Luxury', () => {
    expect(BASIC_COUNT).toBe(30);
    expect(LUXURY_COUNT).toBe(20);
    expect(basicEntries).toHaveLength(30);
    expect(luxuryEntries).toHaveLength(20);
    expect(BASIC_COUNT + LUXURY_COUNT).toBe(CATALOG.length);
  });

  it('uses only the two declared tiers', () => {
    for (const entry of CATALOG) {
      expect(['basic', 'luxury']).toContain(entry.tier);
    }
  });

  it('matches the authoritative Basic names exactly, in order', () => {
    expect(basicEntries.map((entry) => entry.name)).toEqual(EXPECTED_BASIC);
  });

  it('matches the authoritative Luxury names exactly, in order', () => {
    expect(luxuryEntries.map((entry) => entry.name)).toEqual(EXPECTED_LUXURY);
  });

  it('assigns every appliance to a specified room', () => {
    const allowed = new Set<string>(Object.values(ROOM_NAMES));
    for (const entry of CATALOG) {
      expect(allowed.has(entry.room)).toBe(true);
    }
  });

  it('matches the authoritative Basic room distribution', () => {
    expect(countByRoom(basicEntries, ROOM_NAMES.kitchen)).toBe(8);
    expect(countByRoom(basicEntries, ROOM_NAMES.livingRoom)).toBe(4);
    expect(countByRoom(basicEntries, ROOM_NAMES.bedroom)).toBe(4);
    expect(countByRoom(basicEntries, ROOM_NAMES.studyRoom)).toBe(6);
    expect(countByRoom(basicEntries, ROOM_NAMES.bathroom)).toBe(2);
    expect(countByRoom(basicEntries, ROOM_NAMES.balcony)).toBe(2);
    expect(countByRoom(basicEntries, ROOM_NAMES.mainEntranceCommon)).toBe(4);
    expect(countByRoom(basicEntries, ROOM_NAMES.mainEntrance)).toBe(0);
  });

  it('matches the authoritative Luxury room distribution', () => {
    expect(countByRoom(luxuryEntries, ROOM_NAMES.kitchen)).toBe(5);
    expect(countByRoom(luxuryEntries, ROOM_NAMES.livingRoom)).toBe(6);
    expect(countByRoom(luxuryEntries, ROOM_NAMES.bedroom)).toBe(4);
    expect(countByRoom(luxuryEntries, ROOM_NAMES.studyRoom)).toBe(3);
    expect(countByRoom(luxuryEntries, ROOM_NAMES.bathroom)).toBe(1);
    expect(countByRoom(luxuryEntries, ROOM_NAMES.mainEntrance)).toBe(1);
    expect(countByRoom(luxuryEntries, ROOM_NAMES.balcony)).toBe(0);
    expect(countByRoom(luxuryEntries, ROOM_NAMES.mainEntranceCommon)).toBe(0);
  });

  it('exposes exactly the eight specified rooms', () => {
    expect(ROOMS).toHaveLength(8);
    expect([...ROOMS].sort()).toEqual([...Object.values(ROOM_NAMES)].sort());
  });

  it('introduces no rooms beyond the specification', () => {
    const forbidden = ['Hallway', 'Garage', 'Outdoor'];
    for (const room of ROOMS) {
      expect(forbidden).not.toContain(room);
    }
  });

  it('gives every appliance a non-empty name', () => {
    for (const entry of CATALOG) {
      expect(entry.name.trim().length).toBeGreaterThan(0);
    }
  });

  it('uses unique ids and unique names', () => {
    expect(new Set(CATALOG.map((entry) => entry.id)).size).toBe(50);
    expect(new Set(CATALOG.map((entry) => entry.name)).size).toBe(50);
  });

  it('stores no rated wattage or usage-hour default', () => {
    for (const entry of CATALOG) {
      expect(Object.keys(entry).sort()).toEqual(['id', 'name', 'room', 'tier']);
    }
  });

  it('looks up entries by id', () => {
    expect(findCatalogEntry('refrigerator')?.name).toBe('Refrigerator');
    expect(findCatalogEntry('does-not-exist')).toBeUndefined();
  });

  it('labels both tiers', () => {
    expect(TIER_LABELS.basic).toBe('Basic');
    expect(TIER_LABELS.luxury).toBe('Luxury');
  });
});
