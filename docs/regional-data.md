# Regional cooling-centre siting

Confirm the study area after the assistant extracts it from the prompt. The name selects an approved data adapter. The Data tab shows the provider, vintage, demand-zone count, available population fields, and any source error. Files and field values stay out of the language-model prompt.

## Source selection by study area

| Case | Study boundary and demand units | Population and age 65+ | Socioeconomic input |
| --- | --- | --- | --- |
| US city or county | Human-confirmed OpenStreetMap study boundary and US Census TIGER/Line tracts | ACS 5-year, default vintage 2022 | ACS B17001 poverty status and B08201 household vehicle availability |
| Kowloon City or another Hong Kong district | 2021 C&SD district boundary and small TPU groups | 2021 C&SD census counts. Kowloon City has 18 demand zones in the current adapter. | 2021 share of domestic households below HK$10,000 per month |
| Nanshan District, Shenzhen | OpenStreetMap district boundary and eight named street-level subdistrict polygons, matched by name to the official census roster | Shenzhen 2020 Population Census, Tables 1-1 and 3-2. The eight units contain 1,795,826 residents and 83,497 residents aged 65+. | CIESIN GRDI v1 |
| Other supported mainland districts, such as Gulou, Nanjing | Human-confirmed OSM administrative boundary and mapped level-8 street or town polygons | WorldPop Global2 2022 estimates aggregated within the available units, with age 65+ where the provider supplies a complete age breakdown | CIESIN GRDI v1 |
| Other supported international areas | Human-confirmed OSM administrative boundary and projected analysis cells clipped to it | WorldPop Global2 2022 estimates where the provider supports the location | Uploaded or configured data where available |
| Confirmed demand GeoJSON or Shapefile | Uploaded polygons and their combined boundary | Uploaded population and optional age 65+ fields | GRDI for mainland demand polygons. Hong Kong census shares require matching official zone IDs and boundaries. |

## Sources shared across study areas

| Layer | Automatic sources | Local alternative |
| --- | --- | --- |
| Candidate sites | OpenStreetMap for the confirmed boundary | CSV with latitude and longitude columns and a declared coordinate system |
| Heat | ERA5-HEAT UTCI with a configured CDS account. Landsat LST remains a separate layer. | Hourly ERA5-HEAT NetCDF via the backend's `OASIS_UTCI_PATH` |
| Built environment | Landsat surface reflectance, aggregated over clear pixels in demand zones. Runs independently of the thermal input. | — |
| Travel | Quick uses Haversine distance and mode assumptions. Precise uses OpenRouteService network times. | Choose walking, cycling, or driving in Setup |

Whole small TPU groups are assigned to a district by their interior representative point. District totals can differ from the district-level census publication. Hong Kong uses local UTCI day boundaries, and a city district can share an ERA5-HEAT cell with surrounding districts. Household vehicle availability and comparable poverty rates are unavailable for the regional adapter and upload mode. Choose a single travel mode for these runs. The existing facility designation, independent income or other vulnerability uploads, and station-based HKHI ingestion require their own data contracts.

On the map, **Study boundary** is the confirmed outer extent. **Demand zones** carry population and heat indicators. For mainland requests, the map and demand export use named administrative polygons with stable OSM relation IDs. Nanshan pairs current OSM polygons with the 2020 census roster. For other districts, coverage uses the population of the mapped polygons that entered the run. Use authoritative uploads when complete official coverage is required. Each demand zone contributes one routing point. If a regional polygon's geometric centroid falls outside its boundary, the solver uses an interior point. A 15-minute result summarizes modeled access at those points.

Regional place labels and named administrative polygons show the local name alongside the provider's English or Latin-script name where available. When only a non-Latin name is available, the display uses offline Mandarin pinyin for mainland Chinese names and approximate romanization for other scripts. The original names and identifiers are preserved.

In Analysis, the vulnerability PCA uses varying vulnerability inputs available for this run. The pairwise correlation matrix can also include measured NDVI, NDBI and broadband albedo proxies. The environment burden score uses the observed median to fill zones with no usable components. Data checks, Analysis and the report warn when observed scores cover fewer than 50% of demand zones. Correlations use observed scores. The optimizer adjusts positive coefficients across usable inputs. A UTCI field shared across the whole study area can appear on the map with the same temperature in every zone and has no spatial siting effect.

## Public poverty and income data

| Data source | Geography and meaning | Application status |
| --- | --- | --- |
| [World Bank China Poverty and Inequality Platform](https://pip.worldbank.org/country-profiles/CHN) | National poverty estimates by survey year and poverty line | Context for national comparisons |
| [National Bureau of Statistics household survey](https://www.stats.gov.cn/zs/tjws/zytjzbqs/jmrj/202501/t20250121_1958392.html) | National and provincial income statistics, including urban and rural breakdowns | Context for national and provincial comparisons |
| [Hong Kong 2021 small TPU field dictionary](https://static.csdi.gov.hk/csdi-webpage/view/d5c837b46e55558b8d5fd5c18523a6ea/sds_view) | `(dhi_1 + dhi_2) / dh` measures the share of domestic households earning under HK$10,000 per month. | `low_income_household_share`. Verified for all 18 Kowloon City zones. |
| [CIESIN GRDI v1](https://doi.org/10.7927/3xxe-ap97) | Relative deprivation in index points from 0 to 100, at 30 arc-seconds (about 1 km at the equator). Higher scores indicate more deprivation. | `deprivation_index` for mainland China. Valid raster values are averaged by overlapping area with each demand zone. |

Setup names the regional indicator in the weights form. A positive coefficient affects siting when observations vary across the study area. If any demand zones lack observations and the coefficient is applied, the siting objective uses the observed median for those zones. The map and observed correlations retain missing values. Analysis and the report record the source, observed coverage, and applied coefficient.

The first mainland run downloads the public GRDI v1 GeoTIFF (184 MB) to the shared `data/cache/regional` directory. Later runs reuse it. For offline use, place the original GRDI v1 GeoTIFF in that cache or set `OASIS_GRDI_PATH` to its path. Docker mounts `./data/cache` at `/app/data/cache`.

### Docker setup for UTCI

Set `CDSAPI_URL` and `CDSAPI_KEY` in the project-root `.env` after accepting the ERA5-HEAT dataset terms. For pre-downloaded NetCDF files, place them under `data/thermal/` and set `OASIS_UTCI_PATH=/app/data/thermal` in `.env`. Run `docker compose up -d --build` after switching branches or changing credentials.

## Try the workflows

| Test | Paste into the assistant | Check in Data and Results |
| --- | --- | --- |
| Hong Kong | Select 3 candidate cooling centres in Kowloon City, Hong Kong within a 15-minute walk. Prioritize residents aged 65 and over. | Confirm Kowloon City. Check for the 2021 Hong Kong census and 18 small TPU groups. |
| Mainland China | Select 3 candidate cooling centres in Nanshan District, Shenzhen, China within a 15-minute walk. Report coverage for all residents and residents aged 65 and over. | Confirm Nanshan District. Check for the 2020 Shenzhen census, eight named subdistrict polygons and age 65+ in all eight. The demand GeoJSON includes `zone_name` and `GEOID`. |
| Second mainland district | Select 3 candidate cooling centres in Gulou District, Nanjing, Jiangsu, China within a 15-minute walk. | Confirm the Nanjing district from the place results. Verify named OSM subdistricts and WorldPop provenance when both providers are available. |

For either main test, use **OpenStreetMap**, **Walking** and **Quick** in Setup. Turn on **Layers → Demand zones**. Run the task and confirm that the report retains the chosen district, three sites and a 15-minute cutoff. Quick uses approximate travel times. Use **Precise** with a working OpenRouteService configuration to check network times.

### Choose or drop local files

**Use my own data** opens the system file picker. You can also choose files under **Data → Demand polygons and population** or drop them on the map. Choose one GeoJSON, one Shapefile ZIP, or the matching `.shp`, `.shx` and `.dbf` components together. Include the `.prj` for a declared projection and the `.cpg` if supplied. ZIPs should contain a single polygon layer. Signed-in provider credentials are only needed for workflows that call the model.

The map zooms to the uploaded polygons when their coordinates are available. Review the preview and field mapping, then select **Confirm data and open Setup**. In Setup, configure the task and select **Run confirmed agent** when ready.

Map the zone ID and total population, and map age 65+ if available. Files containing only boundaries need a population join before they can drive a siting run. The entire Shenzhen file belongs to the **Shenzhen, China** study area. For a Nanshan-only run use the automatic eight-street layer or upload polygons restricted to Nanshan.

For the upload test, enter “Select 1 cooling centre in Kowloon City, Hong Kong within a 5-minute walk.” Use **Data → Demand polygons and population**, confirm EPSG:4326, and preview six polygons. Choose **Uploaded CSV**, **Walking**, and **Quick** after uploading the example candidate file. The synthetic upload contains 3,490 residents, 821 residents aged 65+ and six candidates. [Demand GeoJSON](examples/hong-kong-demand.geojson) · [Candidate CSV](examples/hong-kong-candidates.csv)

If a mainland district has incomplete OSM polygons or the population service is unavailable, use **Upload demand data** in Data. Upload Polygon or MultiPolygon demand zones with population counts. A confirmed upload takes precedence over automatic data for that place. The study boundary can still be downloaded separately when its provider is available.

If parsing returns HTTP 403 for a model unavailable in your region, test a model available to the backend's network region in **Settings** and resubmit the same prompt. Model access and geographic data lookup are separate steps.

Combine separate boundary and population files in GIS before upload by joining on a stable zone ID. Use one Polygon or MultiPolygon feature per demand zone. Map the ID and total population, plus the optional 65+ count. Choose the coordinates declared by your provider. The demand form accepts EPSG codes such as 4326, CGCS2000 (4490), or Hong Kong 1980 Grid (2326). Set **Candidate coordinates** in **Data** before choosing or dropping a projected candidate CSV. For verified mainland GCJ-02 data, choose the explicit GCJ-02 option for each relevant file. OASIS applies an approximate inverse and uses the resulting WGS84 coordinates in both the map and solver. Check alignment visually against a known landmark. Longitude and latitude ranges alone cannot distinguish GCJ-02 from WGS84.

[Hong Kong C&SD 2021 small TPU groups](https://data.gov.hk/en-data/dataset/hk-censtatd-census_geo-2021-population-census-by-stpu) · [LCSD library locations](https://data.gov.hk/en-data/dataset/hk-lcsd-csdi-libraries) · [HAD halls and community centres](https://data.gov.hk/en-data/dataset/hk-had-json1-chcc)

[OpenStreetMap Nanshan district boundary](https://www.openstreetmap.org/relation/5664195) · [Shenzhen 2020 Population Census Yearbook](https://tjj.sz.gov.cn/attachment/1/1540/1540105/10688160.pdf) · [WorldPop API](https://api.worldpop.org/v3/documentation) · [AMap coordinate systems](https://lbs.amap.com/api/javascript-api-v2/guide/transform/convertfrom)
