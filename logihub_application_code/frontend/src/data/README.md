# Local Korea basemap

`korea-map.json` bundles simplified country outlines from **Natural Earth
5.1.2, 1:50m Admin 0 Countries**, covering South Korea and nearby parts of
North Korea, China, and Japan. Natural Earth data is
[public domain](https://www.naturalearthdata.com/about/terms-of-use/).
The pinned upstream source URL is stored inside the JSON.

The 17 regional label positions come from the repository's
`backend/mocks/group_A_data/region_master.csv`. Country boundaries and regional
centroids are contextual map data, not street maps or routing geometry.

`Map.tsx` projects these shapes into an interactive SVG. It draws warehouse
pins and allocation lines locally, without tile requests, marker image
downloads, API keys, or Leaflet. Both Network Map and Inventory use this map.

To rebuild from the pinned source (network access required only for rebuilding):

```powershell
cd logihub_application_code/frontend
python scripts/prepare-map-data.py
```

The script keeps exterior rings within the Korea region, simplifies them with
0.012-degree tolerance, and rounds coordinates to four decimal places.
