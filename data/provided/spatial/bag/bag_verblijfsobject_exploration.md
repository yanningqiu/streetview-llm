# BAG Verblijfsobject Exploration

- Source API: `https://api.pdok.nl/kadaster/bag/ogc/v2/collections/verblijfsobject/items`
- Query grid: `/Volumes/Extreme SSD/Postdoc_TUDelft/streetview-ai/data/ams_amsterdam_centrum/spatial_landuse/grid_100m/grid_landuse_zones.gpkg`
- Query bbox (EPSG:4326): `4.874434, 52.357933, 4.932969, 52.388581`
- Downloaded verblijfsobjecten: `78,059`
- Objects with `gebruiksdoel`: `78,059`

## Main takeaway

- BAG `verblijfsobject` data include a per-object `gebruiksdoel` field, so they can directly distinguish `woonfunctie` from non-residential functions such as `winkelfunctie`, `kantoorfunctie`, and `logiesfunctie`.
- This makes BAG suitable for residential-density indicators that are closer to building use than the current OSM `share_residential` proxy.

## Top usage categories

- `woonfunctie`: 64,979 objects (83.2%); summed oppervlakte 5,098,231 m^2
- `winkelfunctie`: 3,607 objects (4.6%); summed oppervlakte 771,714 m^2
- `kantoorfunctie`: 3,112 objects (4.0%); summed oppervlakte 2,048,641 m^2
- `overige_gebruiksfunctie`: 2,457 objects (3.1%); summed oppervlakte 520,587 m^2
- `bijeenkomstfunctie`: 2,412 objects (3.1%); summed oppervlakte 1,354,338 m^2
- `industriefunctie`: 1,953 objects (2.5%); summed oppervlakte 309,361 m^2
- `logiesfunctie`: 361 objects (0.5%); summed oppervlakte 659,139 m^2
- `onderwijsfunctie`: 120 objects (0.2%); summed oppervlakte 431,429 m^2

## Example residential-density indicator

- Grid-level `woonfunctie` density can be defined as `bag_vbo_density_woonfunctie_per_km2`.
- In the current 100 m grid, median `woonfunctie` density is `2836.1` objects/km^2` and max is `15528.5` objects/km^2`.
