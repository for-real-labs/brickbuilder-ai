import { describe, expect, it } from 'vitest';
import shippingCountries from '../src/data/shippingCountries.json';
import transitDays from '../src/data/brickwithTransitDays.json';
import { getShippingDays } from '../src/utils/orderDelivery';

describe('shipping days', () => {
  it('matches every snapshot entry to a checkout destination and a valid transit window', () => {
    const destinations = new Set(shippingCountries.map(({ code }) => code));
    for (const [code, methods] of Object.entries(transitDays)) {
      expect(destinations.has(code)).toBe(true);
      for (const [from, through] of Object.values(methods)) {
        expect(Number.isInteger(from) && Number.isInteger(through)).toBe(true);
        expect(from).toBeGreaterThan(0);
        expect(through).toBeGreaterThanOrEqual(from);
      }
    }
  });

  it('uses the default range before a country is selected', () => {
    expect(getShippingDays('')).toBe('8-12 days');
  });

  it('uses standard transit days when provided and fast transit days for fast-only destinations', () => {
    expect(getShippingDays('AE')).toBe('8-12 days');
    expect(getShippingDays('US')).toBe('8-15 days');
    expect(getShippingDays('CN')).toBe('2-5 days');
  });

  it('leaves the window empty for destinations without a reported quote', () => {
    expect(getShippingDays('AQ')).toBeNull();
    expect(getShippingDays('toString')).toBeNull();
  });
});
