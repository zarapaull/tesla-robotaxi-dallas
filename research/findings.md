# Research findings: Tesla Robotaxi Dallas expansion

Last checked: **2026-12-11**. Robotaxi facts change often, so re-check anything marked *volatile* before citing it.
Legend: ✅ = confirmed against the page in a second check, ⚠️ = single source or sources disagree, ❓ = not verified.

## Summary (5 lines)
1. Dallas launched in **April 2026** with a ~31 sq mi zone around Highland Park / downtown–Northwest Hwy. It has grown three times since (late Aug, Nov 20, Nov 25) to **~150 sq mi**. All sq mi figures are a volunteer tracker's estimates, not Tesla's.
2. The current zone **crosses I-635** and already includes Carrollton, Farmers Branch, Addison and south Richardson. **So the north corridor is partly inside the boundary already.** The open question is whether Plano, Frisco, etc. come *next*, or another direction scores better.
3. **Backtest candidates:** the late-August expansion (31 → 81 sq mi) and the Nov 25 one (82 → 150 sq mi). Official before/after maps exist only as images on Tesla's @robotaxi X account. **No downloadable polygon exists. We must hand-trace them.**
4. Dallas runs **unsupervised**, 24 hours since Nov 12 (*volatile*). Fleet size is not published. Waymo has been in Dallas since Feb 2026 and open to everyone since Aug 4.
5. All core datasets are free. **TxDOT crash data is the awkward one:** it needs a one-time registration for bulk CSV, or a smaller web query tool.

## 1. Dallas service-boundary history

| Date | Change | Approx. size | Sources |
|---|---|---|---|
| 2026-04-18 to 20 ⚠️ | Launch (alongside Houston). Downtown north to Northwest Highway, centered on Highland Park. | ~31 sq mi | [Electrek](https://electrek.co/2026/04/18/tesla-robotaxi-launches-dallas-houston-small-geofences/), [InsideEVs](https://insideevs.com/news/793419/tesla-robotaxi-dallas-houston-texas-network/), [Fox 4](https://www.fox4news.com/news/tesla-launches-driverless-robotaxi-dallas), [Richardson-Garland Herald](https://richardson-garlandherald.com/2026/11/27/tesla-expands-driverless-robotaxi-service-into-south-richardson/) ✅ |
| Late Aug 2026 (Tesla map posted 08-29) | West past Hwy 183 toward Irving; east toward I-635; south below Hwy 30 along I-35E. | 31 → ~81 sq mi ✅ | [Not a Tesla App](https://www.notateslaapp.com/news/4632/tesla-expands-robotaxi-geofences-in-dallas-and-austin) ✅, [Tesla North](https://teslanorth.com/2026/08/30/tesla-robotaxi-dallas-wider) |
| 2026-11-20 ⚠️ | ~1 sq mi added in the NE corner along US-75, incl. The Hill Supercharger. | 81 → ~82 sq mi | [Not a Tesla App](https://www.notateslaapp.com/news/5055/tesla-expands-dallas-robotaxi-area-by-a-whole-square-mile) (single source) |
| 2026-11-25 | Big north expansion, crossing I-635 for the first time. | 82 → ~150 sq mi (+83%) ✅ | [Not a Tesla App](https://www.notateslaapp.com/news/5081/tesla-nearly-doubles-dallas-robotaxi-service-area) ✅, [Herald](https://richardson-garlandherald.com/2026/11/27/tesla-expands-driverless-robotaxi-service-into-south-richardson/) ✅, [Tesla Oracle](https://www.teslaoracle.com/2026/11/27/tesla-expands-dallas-tx-robotaxi-geofence-83-after-cybercab-launch-watch-user-reviews-more/), [Wikipedia](https://en.wikipedia.org/wiki/Tesla_Robotaxi) |

No changes were found between April and August, or after Nov 25. That is absence of evidence, not proof.

**Current boundary (as of the Nov 25 map)**
- Includes: all of downtown, Highland Park and University Park, Love Field, Uptown, Victory Park, and the Discovery District. North of I-635 it includes Carrollton, Farmers Branch, Addison and Richardson ✅.
- Richardson portion: from LBJ Freeway north to about Arapaho Rd, with the east edge a short distance east of US-75. Garland is not served. ✅ (Herald, which compared the map to city limits; single source)
- The NW edge touches Irving, which isn't served yet ⚠️ (Tesla Oracle only).
- **No checked source places Plano, Frisco or McKinney in the zone** ✅.
- Unknown: the exact west, south and north limits.

**Where sources disagree**
- Launch date: announced 04-18 (Electrek, Wikipedia) vs. rides starting Mon 04-20 (Fox 4).
- August edges: "west past Hwy 183, east toward I-635" (Tesla North) vs. "westward toward Irving" (Not a Tesla App). These are compatible but not identical.
- All square-mile figures come from the volunteer [Robotaxi Tracker](https://robotaxitracker.com). Tesla publishes none.

**Boundary files (`research/boundaries/`), added 2026-12-11**
- `dallas_2026-11-25_current.geojson`: the current zone.
  - Source: [Robotaxi Tracker](https://robotaxitracker.com)'s service-areas data, which it says comes from the Tesla Robotaxi app's fleet-area data. The source states no license, so we attribute it.
  - Its computed area is **150.4 sq mi, exactly the reported figure** ✅. Its north edge, at about 32.956°N, lines up with Arapaho Rd, as the Herald describes.
- `dallas_2026-11-20_pre_expansion.geojson`: the zone just before the Nov 25 expansion.
  - **Hand-traced** from Tesla's "Old vs New" image (via [Not a Tesla App](https://www.notateslaapp.com/news/5081/tesla-nearly-doubles-dallas-robotaxi-service-area)).
  - The south and west edges reuse the current polygon's vertices, because the image shows them unchanged.
  - It's georeferenced against the image's Downtown Dallas and Highland Park labels, both within about 0.005°.
  - Computed area: **85.6 sq mi vs. ~82 reported (~4% high)**. Treat it as roughly ±0.5 km.
- Landmark check: Downtown, Highland Park, NorthPark and The Hill fall inside both. The Galleria and Richardson CORE are inside only the current zone. Plano, Garland and central Irving are outside both ✅.
  - Love Field sits right on the traced old edge, so whether it was in the old zone can't be told at this precision.
- The launch (April) boundary isn't traced yet. It's only needed if we also backtest the August expansion.
- The same data source also has Waymo's and Avride's Dallas polygons, for a competitor layer later.

## 2. Operations, fleet, pricing, competitors (*volatile*)
- **Supervision:** unsupervised, with no safety monitor in the car ([Wikipedia](https://en.wikipedia.org/wiki/Tesla_Robotaxi), [Fox 4](https://www.fox4news.com/news/tesla-launches-driverless-robotaxi-dallas)). Remote assistance may still exist.
- **Hours:** 6am–2am at launch (Fox 4); 24 hours since 2026-11-12 (Wikipedia) ⚠️. Each is single-source.
- **Pricing:** introductory $3.25 + $1.00/mile (Fox 4, quoting Tesla) ⚠️. An older $3.00 + $1.40/mile formula also circulates, so the current price is unverified.
- **Vehicles:** Model Y. Public Cybercab rides in Dallas since 2026-11-19.
- **Fleet:** no Dallas number. Texas-wide registry on 2026-12-04: 1,958 Tesla vehicles authorized (1,224 Cybercab + 734 Model Y), which is not the same as in service ⚠️ (Wikipedia).
- **Waymo Dallas:**
  - Select riders from 2026-02-24 ([CBS Texas](https://www.cbsnews.com/texas/news/waymo-driverless-robotaxis-dallas-app-rideshare-available), [Waymo](https://waymo.com/blog/2026/02/dallas-houston-san-antonio-orlando/)); open to all from 2026-08-04 ([Morningstar](https://www.morningstar.com/news/dow-jones/202608049170/waymo-expands-services-to-everyone-in-dallas)).
  - Areas: Downtown, Uptown, Turtle Creek, Deep Ellum, University Park, Highland Park, Oak Lawn and South Dallas.
  - Paused in May because of flooding. Love Field was not served as of Aug.
  - Exact boundary ❓.

## 3. Dataset catalog (lean plan)

| Dataset | URL | License | Format | Freshness | Difficulty / key |
|---|---|---|---|---|---|
| Census ACS 5-yr (tract): population B01003, income B19013, vehicles B25044 | [ACS API](https://www.census.gov/data/developers/data-sets/acs-5year.html) | Public domain | JSON API, CSV, TIGER shapefiles | 2020–2024 vintage, released 2026-01-29 | Easy. Free API key recommended. Growth = compare two vintages. |
| LEHD LODES 8, Texas (jobs by block: wac/rac/od) | [LODES8/tx](https://lehd.ces.census.gov/data/lodes/LODES8/tx/) | Public domain | .csv.gz plus crosswalk | Folder updated 2026-10-19; latest data year ❓ | Easy–medium. No key. |
| TxDOT CRIS crashes | [TxDOT crash data](https://www.txdot.gov/data-maps/crash-reports-records/crash-data-analysis-statistics.html), [CRIS guide (PDF)](https://www.txdot.gov/content/dam/docs/division/trf/crash-records/cris-guide.pdf) | Not stated ❓ | Web query tool or bulk CSV | 2014 to present | **Medium–hard.** Bulk extract needs a one-time registration. Query tool may cap results ❓ (~50k table / 5k map). |
| OpenStreetMap roads | [Geofabrik Texas](https://download.geofabrik.de/north-america/us/texas.html), [OSMnx](https://osmnx.readthedocs.io/) | ODbL ❓ | PBF, or Overpass via OSMnx | Daily | Easy. No key. |
| Trip generators | — (list from general knowledge ❓, to geocode) | — | — | — | Airports: DFW, Love Field. Districts: Legacy West, Addison, Galleria, NorthPark, Uptown/Victory Park, Richardson CORE. Venues: The Star, AT&T Stadium, Globe Life Field, AAC, Fair Park. Campuses: SMU, UTD, UT Southwestern, UNT. |

## 4. Texas AV law (source: [TxDMV AV program](https://www.txdmv.gov/AVprogram))
- **SB 2807** (2025) took effect 2025-09-01 ([bill text](https://www.capitol.state.tx.us/tlodocs/89R/billtext/pdf/SB02807F.pdf)). Its TxDMV rules took effect 2026-02-27.
- Commercial driverless operators need TxDMV authorization, enforced from 2026-05-28. Each vehicle is certified for following traffic law, a recording device, a minimal-risk fallback, and Texas registration and insurance. Operators also file an emergency plan with DPS.
- TxDMV can suspend or revoke an authorization if a vehicle endangers the public.
- **The state sets no geographic limits, so the service area is Tesla's own choice.** That's why our model is about *business* criteria (demand vs. difficulty), not legal ones.

## Open questions / next checks
1. Hand-trace the three boundary maps. **This is the biggest gap for the backtest.**
2. Confirm that no part of Plano or Frisco is inside the zone.
3. Find the latest LODES data year; confirm the CRIS registration terms and the OSM license.
4. Waymo's Dallas boundary, for a competitor layer later.
5. Almost all boundary facts rest on Tesla's X images plus one volunteer tracker. State this in the README's limitations.
