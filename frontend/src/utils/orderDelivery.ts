import brickwithTransitDays from '../data/brickwithTransitDays.json';

type TransitMethods = { standard?: number[]; fast?: number[] };
const transitByCountry: Readonly<Record<string, TransitMethods | undefined>> = brickwithTransitDays;

export function getShippingDays(country: string, method?: keyof TransitMethods) {
  if (!country) return '8-12 days';
  if (!Object.hasOwn(transitByCountry, country)) return null;

  const methods = transitByCountry[country];
  const transit = method ? methods?.[method] : methods?.standard ?? methods?.fast;
  return transit ? `${transit[0]}-${transit[1]} days` : null;
}
