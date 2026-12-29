import { useEffect, useState } from 'react';

export interface Station {
  en: string;
  ta: string | null;
  lat: number;
  lon: number;
}
export interface TransitLine {
  id: string;
  main: string;
  name: string;
  stations: Station[];
  branch: Station[];
  /** pieces of [lat, lon] points */
  shape: [number, number][][];
}
export interface Transit {
  lines: TransitLine[];
  places: string[];
}

let once: Promise<Transit> | null = null;
/** The metro and suburban lines (OpenStreetMap) and the known place names, read once. Null until they arrive. */
export function useTransit(): Transit | null {
  const [t, setT] = useState<Transit | null>(null);
  useEffect(() => {
    let on = true;
    once ??= fetch('/api/transit')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .catch((e) => {
        once = null;                      // try again the next time a page asks
        throw e;
      });
    once.then((v) => on && setT(v)).catch(() => {});
    return () => {
      on = false;
    };
  }, []);
  return t;
}

/** The part of a line between two stations, or the whole line when the ends are not both on it. */
export function lineShape(l: TransitLine, from?: string | null, to?: string | null): [number, number][][] {
  const at = (n?: string | null) => l.stations.find((s) => n && s.en.replace(/^Chennai | Junction$/g, '') === n.replace(/^Chennai | Junction$/g, ''));
  const [a, b] = [at(from), at(to)];
  if (!a || !b || a === b) return l.shape;
  const near = (p: [number, number], s: Station) => (p[0] - s.lat) ** 2 + (p[1] - s.lon) ** 2;
  for (const part of l.shape) {
    const idx = [a, b].map((s) => part.reduce((best, p, i) => (near(p, s) < near(part[best], s) ? i : best), 0));
    // both ends must really lie on this piece (about 300 m)
    if ([a, b].every((s, k) => near(part[idx[k]], s) < 0.003 ** 2)) {
      const cut = part.slice(Math.min(...idx), Math.max(...idx) + 1);
      if (cut.length > 1) return [cut];
    }
  }
  return l.shape;
}
