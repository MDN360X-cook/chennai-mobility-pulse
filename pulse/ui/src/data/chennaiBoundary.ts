/**
 * Greater Chennai Corporation (GCC) boundary: an APPROXIMATE, hand-drawn polygon, not an official survey. It is used only to
 * dim the map outside the city; incidents outside it (e.g. Tambaram) still appear. Zones it is meant to cover:
 * Zone 1 (Tiruvottiyur), Zone 2 (Manali), Zone 3 (Madhavaram), Zone 4 (Tondiarpet),
 * Zone 5 (Royapuram), Zone 6 (Thiru. Vi. Ka. Nagar), Zone 7 (Ambattur), Zone 8 (Anna Nagar),
 * Zone 9 (Teynampet), Zone 10 (Kodambakkam), Zone 11 (Valasaravakkam), Zone 12 (Alandur),
 * Zone 13 (Adyar), Zone 14 (Perungudi), Zone 15 (Sholinganallur).
 */

// Format: [lat, lng]
export const CHENNAI_GCC_BOUNDARY: [number, number][] = [
  // Northern Sector: Ennore Creek & Tiruvottiyur
  [13.2325, 80.3285],
  [13.2180, 80.3260],
  [13.1950, 80.3120],
  [13.1700, 80.2980],
  [13.1550, 80.2840],
  // North-Western Sector: Manali & Madhavaram
  [13.1720, 80.2450],
  [13.1680, 80.2180],
  [13.1510, 80.1880],
  // Western Sector: Ambattur Industrial Estate & Puzhal Lake flank
  [13.1320, 80.1650],
  [13.1180, 80.1420],
  [13.0950, 80.1380],
  [13.0780, 80.1410],
  // South-Western Flank: Maduravoyal, Porur, Ramapuram, Alandur
  [13.0610, 80.1490],
  [13.0420, 80.1510],
  [13.0250, 80.1680],
  [13.0080, 80.1820],
  [12.9860, 80.1740],
  // Southern Sector: Pallavaram/Meenambakkam flank towards Pallikaranai & Tambaram border
  [12.9650, 80.1820],
  [12.9420, 80.1980],
  [12.9180, 80.2050],
  // Southernmost Tip: Sholinganallur & Semmancheri / OMR IT Expressway corridor
  [12.8750, 80.2180],
  [12.8680, 80.2350],
  [12.8720, 80.2480],
  // Coastline Turn: Akkarai / Injambakkam on East Coast Road (ECR)
  [12.8850, 80.2520],
  // Eastern Sector: Bay of Bengal Coastline running northwards
  [12.9150, 80.2580], // Sholinganallur / Uthandi coastal stretch
  [12.9480, 80.2620], // Neelankarai
  [12.9750, 80.2660], // Thiruvanmiyur / Valmiki Nagar Beach
  [12.9980, 80.2710], // Besant Nagar / Elliot's Beach
  [13.0120, 80.2780], // Adyar River Estuary
  [13.0320, 80.2820], // Santhome Beach
  [13.0550, 80.2860], // Marina Beach / Light House
  [13.0780, 80.2920], // Marina Beach North / Anna Memorial
  [13.0880, 80.2960], // Chennai Port Trust / Napier Bridge
  [13.1120, 80.3020], // Royapuram Fishing Harbour
  [13.1350, 80.3080], // Tondiarpet foreshore
  [13.1650, 80.3150], // Tiruvottiyur sea front
  [13.1950, 80.3220], // Ernavoor coast
  [13.2325, 80.3285], // Back to Ennore Creek origin
];

/**
 * GeoJSON Mask Polygon that darkens everything outside Greater Chennai Corporation.
 * It defines an outer ring covering the globe and an inner ring (hole) tracing the GCC boundary.
 */
export const CHENNAI_OUTSIDE_MASK_GEOJSON: GeoJSON.FeatureCollection = {
  type: 'FeatureCollection',
  features: [
    {
      type: 'Feature',
      properties: {
        name: 'Outside Greater Chennai Corporation Mask',
      },
      geometry: {
        type: 'Polygon',
        coordinates: [
          // Outer global bounding ring [lng, lat]
          [
            [-180, 85],
            [180, 85],
            [180, -85],
            [-180, -85],
            [-180, 85],
          ],
          // Inner ring (hole for Chennai) - in [lng, lat] order
          CHENNAI_GCC_BOUNDARY.map(([lat, lng]) => [lng, lat]),
        ],
      },
    },
  ],
};
