# Spatial Database Benchmarking Comparing PostgreSQL/PostGIS against MongoDB

This benchmarking test compares the spatial indexing, data ingestion, and query latency of PostgreSQL/PostGIS with GiST index and MongoDB with 2dsphere index, using Malaysian OpenStreetMap POI datasets from 100 to 100,000 records total.

## Files found in the repository 

* `database project.py` — Data preprocessing script to prepare scaled POI datasets from raw GeoJSON files
* `load_data.py` — Loads the prepared datasets and administrative boundaries into PostgreSQL/PostGIS and MongoDB and builds spatial indexes
* `run_full_benchmark.py` — Executes spatial benchmark queries and records ingestion, indexing, and query latency metrics
* `plot_results.py` — Generates visual comparison charts from the benchmark CSV outputs
* `data/mys_admin2.geojson` — Malaysian Level-2 administrative boundary polygons used for spatial queries
* `ingestion_index_metrics.csv` — Recorded ingestion and index build metrics
* `query_benchmark_results.csv` — Recorded query latency results across dataset scales
* `figure1_latency_100k.png` — Query latency comparison chart for the 100,000-record dataset
* `figure2_scalability.png` — Scalability comparison chart across dataset sizes
* `Screenshots/` — Execution plan (`EXPLAIN`) screenshots confirming index usage on 100,000 records

## Excluded Large / Local Files

The following files are intentionally excluded from this repository:
* `data/points_of_interest.geojson` — Excluded because it exceeds GitHub's 100 MB per-file upload limit. Place your copy of the Malaysian OpenStreetMap POI export inside `data/` before running the preprocessing script. (https://github.com/HashiusBrownius/Database-Project/releases/download/v1.0-data/points_of_interest.geojson)
* `prepared_data/` — Generated dataset slices (`pois_100.json`, `pois_1000.json`, `pois_10000.json`, `pois_100000.json`, `admin_boundaries.json`), which can be regenerated locally via `database project.py`.

## How to Reproduce

1. Ensure **PostgreSQL (with PostGIS)** and **MongoDB** are installed and running locally.
2. Place `points_of_interest.geojson` inside the `data/` folder alongside `mys_admin2.geojson`.
3. Run the scripts in order:
   ```bash
   python "database project.py"
   python load_data.py
   python run_full_benchmark.py
   python plot_results.py
