# Accessible Singapore Property Data Sources

> **Non-normative historical research.** Source descriptions, access methods,
> licensing notes, and availability are dated evidence that must be re-verified
> before reuse. Feature mappings and integration phases are not roadmap or
> implementation authorization; see the [package proposal](../../proposal.md).

Research catalog of government and public data sources that were considered for
the original V2 ideas. Each source is documented with access method, update
frequency, data fields, licensing, and historical applicability.

---

## Table of Contents

1. [URA Data Service API (Private Property Transactions & Rentals)](#1-ura-data-service-api)
2. [URA REALIS (Subscription)](#2-ura-realis-subscription)
3. [HDB Resale Flat Prices (data.gov.sg)](#3-hdb-resale-flat-prices)
4. [HDB Rental Data (data.gov.sg)](#4-hdb-rental-data)
5. [BCA Building Information (data.gov.sg)](#5-bca-building-information)
6. [OneMap APIs (SLA)](#6-onemap-apis)
7. [SLA Cadastral Land Parcels (data.gov.sg)](#7-sla-cadastral-land-parcels)
8. [MOE School Data (data.gov.sg)](#8-moe-school-data)
9. [LTA DataMall (Transport)](#9-lta-datamall)
10. [URA Property Data on data.gov.sg](#10-ura-property-data-on-datagovsg)
11. [V2 Feature Mapping](#v2-feature-mapping)
12. [Integration Priority](#integration-priority)

---

## 1. URA Data Service API

**Provider**: Urban Redevelopment Authority (URA)
**URL**: https://www.ura.gov.sg/maps/api/
**Developer Portal**: https://www.developer.tech.gov.sg/products/categories/data-and-apis/ura-apis/overview
**Status**: Already partially integrated in V1 (PMI_Resi_Transaction only)

### Access Method

- REST API (JSON responses)
- Requires free developer registration at https://eservice.ura.gov.sg/maps/api/reg.html
- Two-step auth: AccessKey (permanent, issued on registration) + Token (daily, obtained via POST to token endpoint)
- Token URL: `https://www.ura.gov.sg/uraDataService/insertNewToken.action`
- Data URL pattern: `https://www.ura.gov.sg/uraDataService/invokeUraDS?service=<SERVICE_NAME>`

### Available Services

| Service | Description | Update Frequency | Batches |
|---------|-------------|------------------|---------|
| `PMI_Resi_Transaction` | Private residential sale transactions (past 5 years) | Every Tuesday and Friday (end of day) | 4 |
| `PMI_Resi_Rental` | Private residential rental contracts (past 5 years) | 15th of every month | 4 |
| `PMI_Resi_Rental_Median` | Median rentals for non-landed residential (past 3 years, min 10 contracts) | 4th Friday of Jan/Apr/Jul/Oct | 1 |
| `PMI_Resi_Developer_Sales` | Developer sale prices for completed/uncompleted units and ECs (past 3 years) | Weekly | 4 |
| `PMI_Resi_Pipeline` | Project pipeline data by developer (latest quarter) | Quarterly | 1 |
| `Car_Park_Availability` | URA car park available lots | Real-time | 1 |
| `Planning_Decision` | Written Permission granted/rejected by URA | Ad-hoc | - |

### Key Data Fields

**PMI_Resi_Transaction** (already integrated):
- `project`, `street`, `area` (sqft range), `floorRange`, `noOfUnits`, `contractDate` (MMYY), `typeOfSale`, `price`, `propertyType`, `district`, `typeOfArea`, `tenure`, `nettPrice`

**PMI_Resi_Rental** (high priority for V2):
- `project`, `street`, `areaSqm` (sqm range), `leaseDate` (MMYY), `district`, `propertyType`, `noOfBedRoom`, `monthlyRent`

**PMI_Resi_Rental_Median**:
- `project`, `street`, `district`, `medianRent`, `median_rentSqm`, `noOfRentalContract`, `refPeriod`

**PMI_Resi_Developer_Sales**:
- `project`, `street`, `developer`, `typeOfArea`, `tenure`, `noOfUnits`, `launchDate`, `completionDate`, transactions nested with `price`, `area`, `floorRange`, `contractDate`

### Licensing

- Singapore Open Data Licence (free, perpetual, royalty-free, worldwide)
- Attribution required (acknowledge URA as source)
- No endorsement implication allowed

### V2 Relevance

- **Price trend forecasting**: PMI_Resi_Transaction + PMI_Resi_Rental for historical time series
- **Comparative market analysis**: PMI_Resi_Rental_Median for benchmark comparisons
- **HDB support**: Not applicable (private residential only)
- **Neighborhood scoring**: Planning_Decision for development activity indicators

---

## 2. URA REALIS (Subscription)

**Provider**: Urban Redevelopment Authority (URA)
**URL**: https://www.ura.gov.sg/reis/subscribe
**Brochure**: https://www.ura.gov.sg/-/media/Corporate/Property/REALIS/User%20Guide/REALIS_eBrochure.pdf

### Access Method

- Web-based subscription system (not API-accessible)
- Annual subscription (paid)
- Provides granular unit-level transaction data, vacancy rates, price/rental indices
- Time-series database: prices, rentals, stock, vacancy, supply pipeline

### Data Fields (beyond free API)

- Unit-level sale transactions: address, type of sale, transacted price, sale date, tenure, unit size
- Stock and vacancy of private residential properties
- Price and rental indices by property type and location
- Supply pipeline by planning area

### Licensing

- Paid subscription (annual)
- Terms restrict redistribution

### V2 Relevance

- **Price trend forecasting**: Richest data source for historical trends, but cost/redistribution restrictions may limit use
- **Recommendation**: Use free URA API data first; evaluate REALIS subscription only if free API data proves insufficient for forecasting accuracy

---

## 3. HDB Resale Flat Prices

**Provider**: Housing & Development Board (HDB) via data.gov.sg
**Dataset URL**: https://data.gov.sg/datasets/d_8b84c4ee58e3cfc0ece0d773c8ca6abc/view
**Collection URL**: https://data.gov.sg/collections/189/view
**Dataset ID**: `d_8b84c4ee58e3cfc0ece0d773c8ca6abc`

### Access Method

- REST API via data.gov.sg (JSON)
- No API key required for testing; API key recommended for production
- Endpoint: `https://data.gov.sg/api/action/datastore_search?resource_id=d_8b84c4ee58e3cfc0ece0d773c8ca6abc`
- CSV download also available
- Rate limits (per 10 seconds): unauthenticated 4 calls, dev key 8 calls, prod key 20 calls

### Update Frequency

- Monthly (typically by 17th of the month for the previous month's registrations)
- Data available from January 2017 onwards (registration-date based)
- Historical datasets available back to 1990 (approval-date based, separate dataset IDs)

### Data Fields

| Field | Description | Example |
|-------|-------------|---------|
| `month` | Transaction month (YYYY-MM) | `2025-12` |
| `town` | HDB town | `ANG MO KIO` |
| `flat_type` | Flat type | `4 ROOM` |
| `block` | Block number | `123` |
| `street_name` | Street name | `ANG MO KIO AVE 4` |
| `storey_range` | Floor range | `07 TO 09` |
| `floor_area_sqm` | Floor area in sqm | `93` |
| `flat_model` | Flat model | `New Generation` |
| `lease_commence_date` | Lease commencement year | `1979` |
| `remaining_lease` | Remaining lease (years months) | `53 years 04 months` |
| `resale_price` | Transacted price (SGD) | `350000` |

### Licensing

- Singapore Open Data Licence
- Free, perpetual, royalty-free
- Attribution required

### V2 Relevance

- **HDB support**: Primary data source for HDB resale pricing and PSF computation
- **Price trend forecasting**: Monthly transaction data enables time-series analysis by town/flat-type
- **Expanded geography**: Town-level data covers all HDB estates across Singapore
- **Comparative market analysis**: Cross-town price comparison for HDB flats

---

## 4. HDB Rental Data

**Provider**: Housing & Development Board (HDB) via data.gov.sg

### Available Datasets

#### 4a. Renting Out of Flats (from Jan 2021)

**Dataset ID**: `d_c9f57187485a850908655db0e8cfe651`
**URL**: https://data.gov.sg/datasets/d_c9f57187485a850908655db0e8cfe651/view

- Individual rental approval records
- Fields: `rent_approval_date`, `town`, `block`, `street_name`, `flat_type`, `monthly_rent`
- Update frequency: Monthly
- Caveat: Rental amounts are owner-declared and not verified by HDB

#### 4b. Median Rent by Town and Flat Type

**Dataset ID**: `d_23000a00c52996c55106084ed0339566`
**URL**: https://data.gov.sg/datasets/d_23000a00c52996c55106084ed0339566/view

- Aggregated median rent by town and flat type
- Fields: `quarter`, `town`, `flat_type`, `median_rent`
- Update frequency: Quarterly

#### 4c. Renting Out of Flat Approvals by Flat Type (Quarterly)

**Dataset ID**: `d_dad4567fc02596774010f765567780e3`
**URL**: https://data.gov.sg/datasets/d_dad4567fc02596774010f765567780e3/view

- Aggregate approval counts by flat type per quarter

### Licensing

- Singapore Open Data Licence (same as all data.gov.sg)

### V2 Relevance

- **HDB support**: Essential for HDB rental PSF computation and deal scoring
- **Price trend forecasting**: Monthly rental data for trend analysis
- **Comparative market analysis**: Town-level median rent benchmarks

---

## 5. BCA Building Information

**Provider**: Building and Construction Authority (BCA) via data.gov.sg
**Datasets page**: https://data.gov.sg/datasets?agencies=Building+and+Construction+Authority+(BCA)

### Available Datasets

| Dataset | ID | Description | Update Frequency |
|---------|-----|-------------|------------------|
| MCST Information | `d_f988c57e16e99ad3a649aa04572efd1c` | Management Corporation Strata Title: addresses, managing agents | Ad-hoc |
| Green Mark Buildings | `d_c4bd082b48fa7611713f39e23d250c27` | Green Mark certified buildings: rating, cert date, expiry | Ad-hoc |
| Building Energy Performance | Collection 22 | Energy consumption data by building type and efficiency | Annual |
| Registered Contractors | `d_dcda79be4aded5f9e769b8e23ff69b47` | Licensed builders and contractors | Monthly |

### Access Method

- REST API via data.gov.sg (same authentication and rate limits as other data.gov.sg datasets)
- CSV download available

### Key Data Fields

**MCST Information**:
- `mcst_no`, `name`, `address`, `managing_agent`, `total_units`, `type_of_development`

**Green Mark Buildings**:
- `building_name`, `address`, `building_type`, `green_mark_rating` (Platinum/GoldPlus/Gold/Certified), `certificate_date`, `expiry_date`

### Licensing

- Singapore Open Data Licence

### V2 Relevance

- **Neighborhood scoring**: Green Mark rating as a building quality indicator
- **Comparative market analysis**: MCST data for development metadata (total units, managing agent quality)
- Limited direct utility for price analysis

---

## 6. OneMap APIs

**Provider**: Singapore Land Authority (SLA)
**URL**: https://www.onemap.gov.sg/apidocs/
**Status**: Already integrated in V1 for geocoding (address search endpoint only)

### Access Method

- REST API (JSON responses)
- Some endpoints (search, reverse geocode) require no authentication
- Authenticated endpoints require free account registration
- Auth: POST email + password to token endpoint; token valid for 3 days
- Token endpoint: `https://www.onemap.gov.sg/api/auth/post/getToken`

### Available API Services

#### 6a. Address Search (already integrated)

- Endpoint: `https://www.onemap.gov.sg/api/common/elastic/search`
- No auth required
- Returns: `LATITUDE`, `LONGITUDE`, `ADDRESS`, `POSTAL`, `BLK_NO`, `ROAD_NAME`, `BUILDING`

#### 6b. Reverse Geocode

- Endpoint: `https://www.onemap.gov.sg/api/public/revgeocode`
- Returns nearest address for given lat/lon coordinates

#### 6c. Planning Area APIs

- `https://www.onemap.gov.sg/api/public/popapi/getPlanningareaNames` - all 55 planning area names
- `https://www.onemap.gov.sg/api/public/popapi/getPlanningArea` - planning area polygon for given lat/lon
- `https://www.onemap.gov.sg/api/public/popapi/getAllPlanningarea` - all planning area polygons (GeoJSON)
- Returns: planning area name, boundary polygons, region

#### 6d. Population Data APIs (from Department of Statistics)

Authenticated endpoints querying census/planning population data per planning area:
- Economic status, education, ethnic group, household size, income, marital status, age group, dwelling type, tenancy, population density
- Endpoint pattern: `https://www.onemap.gov.sg/api/public/popapi/<statistic_type>?planarea=<name>&year=<year>`
- Available years vary by statistic (typically 2010, 2015, 2020)

#### 6e. Themes API (100+ thematic layers)

- Endpoint: `https://www.onemap.gov.sg/api/public/themesvc/getAllThemesInfo` - list all themes
- Endpoint: `https://www.onemap.gov.sg/api/public/themesvc/retrieveTheme?queryName=<theme>` - get all features for a theme
- Requires authentication

Key themes relevant to property:
- **Hawker Centres**: locations, names
- **Kindergartens / Childcare**: locations, names, capacity
- **Healthcare** (CHAS Clinics, Hospitals, Polyclinics): locations
- **Parks and Nature Reserves**: locations, areas
- **Community Clubs**: locations
- **Supermarkets**: locations
- **Gyms/Sports Facilities**: locations
- **AXS Stations, ATMs**: locations
- **EV Charging Points**: locations

Each theme feature returns: `NAME`, `DESCRIPTION`, `ADDRESSPOSTALCODE`, `ADDRESSSTREETNAME`, `Lat`, `Lng`, `ICON_NAME`, plus theme-specific fields.

#### 6f. Routing API

- Endpoint: `https://www.onemap.gov.sg/api/public/routingsvc/route`
- Modes: `pt` (public transport), `drive`, `walk`, `cycle`
- Returns: route geometry, distance, duration, transfer details (for PT)
- Requires authentication

### Licensing

- Singapore Open Data Licence (via SLA)
- Free, non-commercial and commercial use permitted
- Attribution required

### V2 Relevance

- **Neighborhood scoring**: Themes API for amenity density (hawker centres, parks, clinics, schools, gyms); Routing API for walkability and transit time; Population data for demographic context
- **Expanded geography**: Planning area polygons for area-based analysis beyond CBD
- **HDB support**: Address search already works for HDB addresses
- **Comparative market analysis**: Amenity counts and transit accessibility as comparison dimensions

---

## 7. SLA Cadastral Land Parcels

**Provider**: Singapore Land Authority (SLA) via data.gov.sg
**Collection URL**: https://data.gov.sg/collections/1593/view

### Access Method

- REST API via data.gov.sg
- GeoJSON/SHP download available
- Same rate limits as other data.gov.sg datasets

### Available Datasets

| Dataset | Description |
|---------|-------------|
| Cadastral Land Parcel | Polygon boundaries of all surveyed land parcels in Singapore (nearest cm accuracy) |
| Land Survey District | Survey district boundaries |
| Cadastral Airspace Parcel | Airspace parcel boundaries |

### Key Data Fields

- Parcel polygon geometry (boundary coordinates)
- Lot number, survey district
- Land area

### Update Frequency

- Ad-hoc (updated when new surveys are completed)

### Licensing

- Singapore Open Data Licence

### V2 Relevance

- **Neighborhood scoring**: Land parcel boundaries for precise location-based analysis
- **Expanded geography**: Parcel-level resolution for any location in Singapore
- Low direct priority unless building a land-based valuation model

---

## 8. MOE School Data

**Provider**: Ministry of Education (MOE) via data.gov.sg
**Collection URL**: https://data.gov.sg/collections/457/view

### Available Datasets

| Dataset | ID | Description | Update Frequency |
|---------|-----|-------------|------------------|
| General Information of Schools | `d_688b934f82c1059ed0a6993d2a829089` | Address, contact, nearest MRT/bus for all schools | Annually (July) |
| MOE Programmes | `d_b0697d22a7837a4eddf72efb66a36fc2` | School programmes offered | Annually |
| School Distinctive Programmes | - | Special programmes per school | Annually |
| Subjects Offered | - | Subject listing per school | Annually |

Additionally from LTA:
| LTA School Zone | `d_abf023b48d9bc451484e3d67b562bc5c` | School zone boundaries | Ad-hoc |

### Key Data Fields (General Information of Schools)

- `school_name`, `url_address`, `address`, `postal_code`, `telephone_no`, `email_address`
- `mrt_desc` (nearest MRT station), `bus_desc` (bus services)
- `principal_name`, `cluster`, `zone_code`, `nature_code` (government/aided/independent)
- `sap_ind`, `autonomous_ind`, `gifted_education_ind`, `ip_ind` (programme indicators)
- `type_code` (primary/secondary/JC/CI), `session_code` (single/double session)

### Licensing

- Singapore Open Data Licence

### V2 Relevance

- **Neighborhood scoring**: School proximity is a major factor in Singapore property valuation; school zone overlay on map; school quality indicators (SAP, IP, GEP, Autonomous)
- **Expanded geography**: Complete school location data nationwide
- **Comparative market analysis**: School accessibility as a comparison dimension for family-oriented buyers/renters

---

## 9. LTA DataMall

**Provider**: Land Transport Authority (LTA)
**URL**: https://datamall.lta.gov.sg/
**API Guide**: https://datamall.lta.gov.sg/content/dam/datamall/datasets/LTA_DataMall_API_User_Guide.pdf (v6.7, Feb 2026)

### Access Method

- REST API (JSON responses)
- Free registration required at DataMall portal
- Auth: `AccountKey` header with API key issued on registration
- Base URL: `https://datamall2.mytransport.sg/ltaodataservice/`

### Key API Endpoints for Property Agent

| Endpoint | Description | Update Frequency |
|----------|-------------|------------------|
| `BusStops` | All bus stop codes, names, lat/lon | Ad-hoc |
| `BusRoutes` | Route details including stops and timings | Ad-hoc |
| `BusServices` | Service info, first/last stop, frequencies | Ad-hoc |
| `BusArrivalv2` | Real-time ETA and load at a stop | Real-time |
| `PassengerVolume/BusStops` | Monthly tap in/out by stop (weekday/weekend) | Monthly |
| `PassengerVolume/Train` | Monthly tap in/out by MRT/LRT station | Monthly |
| `PCDRealTime` | MRT/LRT station crowd density (real-time) | Real-time |
| `TrainServiceAlerts` | Service disruptions | Real-time |
| `CarParkAvailability` | HDB/LTA/URA car park lot availability | Real-time |
| `BicycleParking` | Bicycle parking locations within radius | Monthly |
| `GeospatialWholeIsland` | SHP files: cycling paths, taxi stands, train stations, etc. | Quarterly |

### Key Data Fields

**BusStops**:
- `BusStopCode`, `RoadName`, `Description`, `Latitude`, `Longitude`

**Train Station info** (via GeospatialWholeIsland):
- Station name, line, coordinates, station code

**PassengerVolume** (bus/train):
- `YEAR_MONTH`, `DAY_TYPE`, `TIME_PER_HOUR`, `PT_CODE`/`TRAIN_STATION`, `TAP_IN_VOLUME`, `TAP_OUT_VOLUME`

### Licensing

- Singapore Open Data Licence (version 1.0)
- Free, commercial and non-commercial use
- Attribution required

### V2 Relevance

- **Neighborhood scoring**: MRT station proximity (via GeospatialWholeIsland station coordinates or BusStops), bus stop density, passenger volume as connectivity indicator
- **Comparative market analysis**: Transit accessibility scoring per listing
- **Expanded geography**: Complete transport network data nationwide
- **Route planning**: Routing API not needed (OneMap Routing covers this)

---

## 10. URA Property Data on data.gov.sg

**Provider**: URA via data.gov.sg
**Datasets page**: https://data.gov.sg/datasets?agencies=Urban+Redevelopment+Authority+(URA)

### Available Datasets

| Dataset | Description | Update Frequency |
|---------|-------------|------------------|
| Private Residential Transactions (Whole of Singapore, Quarterly) | Quarterly aggregated sale transactions | Quarterly |
| Private Residential Transactions (Core Central Region) | CCR-specific quarterly transactions | Quarterly |
| Private Residential Transactions (Rest of Central Region) | RCR-specific quarterly transactions | Quarterly |
| Private Property Rental Index by Type | Rental index time series | Quarterly |
| Development Register Map | Approved development projects (GeoJSON) | Ad-hoc |
| URA Project (Public) | Project-level metadata | Ad-hoc |
| Master Plan Land Use | Zoning and land use polygons | Ad-hoc |

### V2 Relevance

- **Price trend forecasting**: Quarterly transaction aggregates for trend analysis (supplement to real-time URA API)
- **Neighborhood scoring**: Master Plan land use zoning data
- **Expanded geography**: District/region-level breakdown

---

## Historical V2 Feature Mapping (Not a Roadmap)

This table preserves the original source-to-candidate mapping. `Priority` values
ranked the historical research only; they do not authorize a source integration or
set current backlog priority.

### Price Trend Forecasting

| Source | Data | Priority |
|--------|------|----------|
| URA API (PMI_Resi_Transaction) | 5 years of private sale transactions | HIGH (already integrated) |
| URA API (PMI_Resi_Rental) | 5 years of private rental contracts | HIGH (new integration) |
| HDB Resale Flat Prices | Monthly resale transactions since 2017 | HIGH (for HDB support) |
| HDB Renting Out of Flats | Monthly rental approvals since 2021 | MEDIUM |
| URA API (PMI_Resi_Rental_Median) | Quarterly median rent benchmarks | MEDIUM |
| URA data.gov.sg quarterly datasets | Aggregated quarterly trends | LOW (overlap with API) |

### Neighborhood Scoring

| Source | Data | Priority |
|--------|------|----------|
| OneMap Themes API | 100+ amenity layers (hawker, parks, clinics, schools, gyms) | HIGH |
| OneMap Routing API | Walk/transit time to nearest MRT, amenities | HIGH |
| LTA DataMall (BusStops, GeospatialWholeIsland) | MRT/bus stop locations, station coordinates | HIGH |
| MOE School Data | School locations, quality indicators, zones | HIGH |
| OneMap Population APIs | Demographics per planning area | MEDIUM |
| BCA Green Mark | Building sustainability ratings | LOW |
| SLA Land Parcels | Parcel boundaries for spatial analysis | LOW |

### HDB Support

| Source | Data | Priority |
|--------|------|----------|
| HDB Resale Flat Prices | Transaction prices, flat details, lease info | HIGH |
| HDB Renting Out of Flats | Individual rental records | HIGH |
| HDB Median Rent by Town/Type | Benchmark rental rates | MEDIUM |
| OneMap Address Search | HDB address geocoding (already works) | Already integrated |

### Expanded Geography

| Source | Data | Priority |
|--------|------|----------|
| OneMap Planning Area APIs | All 55 planning area polygons | HIGH |
| LTA DataMall | Transport network nationwide | HIGH |
| MOE School Data | Schools nationwide | MEDIUM |
| URA Master Plan Land Use | Zoning data nationwide | MEDIUM |

### Comparative Market Analysis

| Source | Data | Priority |
|--------|------|----------|
| URA API (PMI_Resi_Rental_Median) | Median rent benchmarks by project | HIGH |
| HDB Median Rent by Town/Type | HDB rental benchmarks | HIGH |
| OneMap Themes (amenities) | Amenity comparison dimensions | MEDIUM |
| LTA DataMall (transport) | Transit accessibility comparison | MEDIUM |

---

## Historical Integration Ordering (Superseded)

This ordering records the original research sequence. It is not a current
priority list, and each source must pass current source-safety, licensing,
doctrine, and dedicated-change review before use.

Recommended order of integration based on V2 feature value, data quality, and implementation effort:

### Phase 1: Core Property Data Expansion

1. **URA PMI_Resi_Rental** -- Private residential rental contracts (extends existing URA integration; critical for rental deal scoring beyond portal scraping)
2. **HDB Resale Flat Prices** -- New property type support (highest demand for HDB data in SG market)
3. **HDB Renting Out of Flats** -- HDB rental data (complements resale for full HDB coverage)

### Phase 2: Neighborhood Intelligence

4. **OneMap Themes API** -- Amenity layer integration (hawker centres, parks, clinics, schools; powers neighborhood scoring)
5. **LTA DataMall BusStops + GeospatialWholeIsland** -- MRT station and bus stop locations (transport accessibility scoring)
6. **MOE School Data** -- School proximity scoring (high impact for family-oriented users)

### Phase 3: Advanced Analytics

7. **OneMap Routing API** -- Walk/transit time computation (walkability scoring)
8. **OneMap Planning Area + Population APIs** -- Area-level demographics and boundaries
9. **URA PMI_Resi_Rental_Median** -- Median rent benchmarks for comparative analysis
10. **BCA Green Mark** -- Building sustainability ratings

### Phase 4: Supplementary

11. **SLA Cadastral Land Parcels** -- Land boundary data (low priority unless building valuation model)
12. **URA data.gov.sg quarterly datasets** -- Aggregated quarterly data (mostly redundant with API)
13. **URA REALIS subscription** -- Evaluate only if free data proves insufficient

---

## Common API Patterns

### data.gov.sg API

All HDB, BCA, MOE, URA, and SLA datasets hosted on data.gov.sg share the same API:

- **Base URL**: `https://data.gov.sg/api/action/datastore_search`
- **Auth**: Optional API key via `x-api-key` header (recommended for production)
- **Rate limits** (per 10 seconds):
  - Unauthenticated: 4 calls (datastore search), 2 calls (downloads)
  - Dev API key: 8 calls (datastore search), 4 calls (downloads)
  - Prod API key: 20 calls (datastore search), 10 calls (downloads)
- **Pagination**: `limit` and `offset` parameters
- **Filtering**: `q` for full-text, `filters` for field-level JSON filters
- **Format**: JSON response with `result.records` array
- **License**: Singapore Open Data Licence (all datasets)

### URA Data Service API

- **Base URL**: `https://www.ura.gov.sg/uraDataService/invokeUraDS`
- **Auth**: `AccessKey` + daily `Token` headers
- **Registration**: Free at https://eservice.ura.gov.sg/maps/api/reg.html
- **Rate limits**: Not publicly documented; reasonable use expected
- **Format**: JSON with `Result` array

### OneMap API

- **Base URL**: `https://www.onemap.gov.sg/api/`
- **Auth**: Some endpoints public; others require JWT token (valid 3 days)
- **Token endpoint**: `POST /api/auth/post/getToken` with email + password
- **Rate limits**: Not explicitly documented
- **Format**: JSON

### LTA DataMall

- **Base URL**: `https://datamall2.mytransport.sg/ltaodataservice/`
- **Auth**: `AccountKey` header with API key from registration
- **Registration**: Free at https://datamall.lta.gov.sg/
- **Rate limits**: Not explicitly documented; reasonable use expected
- **Format**: JSON (OData-style with `value` array)
- **Pagination**: `$skip` parameter (500 records per page)
