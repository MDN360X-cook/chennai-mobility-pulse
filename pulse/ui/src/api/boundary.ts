import { useEffect, useState } from 'react';

/** The Chennai Metropolitan Area as the server uses it (data/cma_boundary.geojson). Rings are [lon, lat]. */
export interface Boundary {
  polygons: [number, number][][][];
  bbox: [number, number, number, number];          // west, south, east, north
  name: string;
  label: string;
  credit: string;
}

/** Shown until the boundary arrives, and when it cannot be read: roughly the same area. */
export const AREA: [[number, number], [number, number]] = [[12.47, 79.55], [13.56, 80.35]];
export const CITY = { center: [13.045, 80.235] as [number, number], zoom: 12 };

let once: Promise<Boundary> | null = null;
export function useBoundary(): Boundary | null {
  const [b, setB] = useState<Boundary | null>(null);
  useEffect(() => {
    let on = true;
    once ??= fetch('/api/boundary')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .catch((e) => {
        once = null;                      // try again the next time a map opens
        throw e;
      });
    once.then((v) => on && setB(v)).catch(() => {});
    return () => {
      on = false;
    };
  }, []);
  return b;
}

/** Everything outside the area, for the dark veil. */
export const outside = (b: Boundary): GeoJSON.Feature<GeoJSON.Polygon> => ({
  type: 'Feature',
  properties: {},
  geometry: { type: 'Polygon', coordinates: [[[-180, 85], [180, 85], [180, -85], [-180, -85], [-180, 85]], ...b.polygons.map((p) => p[0])] },
});
