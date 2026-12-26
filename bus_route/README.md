# Bus route viewer
`build.py` turns the data.gov.my GTFS static feeds into `data/<map>.json`.
The workflow `.github/workflows/update-routes.yml` runs it daily.

## Your own route paths
Add `shapes/<map>.geojson` (for example `shapes/ipoh.geojson`, `shapes/kuala-terengganu.geojson`).
Use a FeatureCollection of LineStrings, each with a `route` property matching the label shown in the viewer:

    {"type":"FeatureCollection","features":[{"type":"Feature",
     "properties":{"route":"T30"},
     "geometry":{"type":"LineString","coordinates":[[101.09,4.59],[101.10,4.60]]}}]}

Draw one line per direction if they differ. Each direction uses the line closest to its stops.
