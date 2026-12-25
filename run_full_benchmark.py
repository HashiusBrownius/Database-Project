import csv
import json
import math
import statistics
import time
from pathlib import Path

import psycopg2
from psycopg2.extras import execute_values
from pymongo import MongoClient, GEOSPHERE

# === CONFIG ===
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "prepared_data"
TIERS = [100, 1000, 10000, 100000]
WARMUP_RUNS = 2
TIMED_RUNS = 20

# Reference point: Bandar Sunway (lon, lat)
REF_LON, REF_LAT = 101.6067, 3.0686
RADIUS_M_Q1 = 2000
RADIUS_M_Q4 = 5000

PG_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "spatial_bench",
    "user": "postgres",
    "password": "your_password_here",  # replace with your PostgreSQL password
}
MONGO_URI = "mongodb://localhost:27017/"
MONGO_DB = "spatial_bench"


def percentile(sorted_vals, pct):
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def measure_query(fn):
    for _ in range(WARMUP_RUNS):
        fn()

    times_ms = []
    result_count = 0
    for _ in range(TIMED_RUNS):
        t0 = time.perf_counter()
        res = fn()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        times_ms.append(elapsed_ms)
        result_count = len(res)

    times_ms.sort()
    mean_ms = statistics.mean(times_ms)
    p95_ms = percentile(times_ms, 95)
    p99_ms = percentile(times_ms, 99)
    qps = 1000.0 / mean_ms if mean_ms > 0 else 0.0

    return {
        "mean_ms": round(mean_ms, 3),
        "p95_ms": round(p95_ms, 3),
        "p99_ms": round(p99_ms, 3),
        "qps": round(qps, 2),
        "result_count": result_count,
    }


def run_postgis(ingestion_rows, query_rows):
    print("\n=== Running PostgreSQL / PostGIS ===")
    conn = psycopg2.connect(**PG_CONFIG)
    cur = conn.cursor()
    cur.execute("CREATE EXTENSION IF NOT EXISTS postgis;")

    # Load admin boundaries
    cur.execute("DROP TABLE IF EXISTS admin_boundaries;")
    cur.execute("""
        CREATE TABLE admin_boundaries (
            id INT PRIMARY KEY,
            district_name TEXT,
            geom GEOMETRY(Geometry, 4326)
        );
    """)
    with open(DATA_DIR / "admin_boundaries.json", "r", encoding="utf-8") as f:
        boundaries = json.load(f)
    boundary_rows = [
        (b["id"], b["district_name"], json.dumps(b["geometry"]))
        for b in boundaries
    ]
    execute_values(
        cur,
        "INSERT INTO admin_boundaries (id, district_name, geom) VALUES %s",
        boundary_rows,
        template="(%s, %s, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))",
    )
    cur.execute("CREATE INDEX idx_admin_geom ON admin_boundaries USING GIST (geom);")
    conn.commit()

    # Pick geofence for Q3
    cur.execute("SELECT id, district_name FROM admin_boundaries WHERE district_name ILIKE '%Petaling%' LIMIT 1;")
    fence_row = cur.fetchone()
    if not fence_row:
        cur.execute("SELECT id, district_name FROM admin_boundaries LIMIT 1;")
        fence_row = cur.fetchone()
    fence_id, fence_name = fence_row
    print(f"Q3 Geofence: {fence_name} (id={fence_id})")

    for tier in TIERS:
        table = f"pois_{tier}"
        with open(DATA_DIR / f"pois_{tier}.json", "r", encoding="utf-8") as f:
            pois = json.load(f)

        cur.execute(f"DROP TABLE IF EXISTS {table};")
        cur.execute(f"""
            CREATE TABLE {table} (
                id INT PRIMARY KEY,
                name TEXT,
                amenity TEXT,
                shop TEXT,
                tourism TEXT,
                geom GEOMETRY(Point, 4326)
            );
        """)
        conn.commit()

        rows = [
            (
                p["id"], p["name"], p["amenity"], p["shop"], p["tourism"],
                p["location"]["coordinates"][0], p["location"]["coordinates"][1],
            )
            for p in pois
        ]

        # Ingestion time
        t0 = time.perf_counter()
        execute_values(
            cur,
            f"INSERT INTO {table} (id, name, amenity, shop, tourism, geom) VALUES %s",
            rows,
            template="(%s, %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))",
            page_size=2000,
        )
        conn.commit()
        ingest_ms = (time.perf_counter() - t0) * 1000.0

        # Index build time
        t0 = time.perf_counter()
        cur.execute(f"CREATE INDEX idx_{table}_geom ON {table} USING GIST (geom);")
        cur.execute(f"CREATE INDEX idx_{table}_amenity ON {table} (amenity);")
        cur.execute(f"ANALYZE {table};")
        conn.commit()
        index_ms = (time.perf_counter() - t0) * 1000.0

        # Storage sizes (MB)
        cur.execute(f"SELECT pg_relation_size('{table}') / (1024.0 * 1024.0);")
        data_mb = cur.fetchone()[0]
        cur.execute(f"SELECT pg_indexes_size('{table}') / (1024.0 * 1024.0);")
        index_mb = cur.fetchone()[0]

        ingestion_rows.append({
            "database": "PostgreSQL/PostGIS",
            "tier": tier,
            "ingestion_time_ms": round(ingest_ms, 2),
            "index_build_time_ms": round(index_ms, 2),
            "data_size_mb": round(data_mb, 4),
            "index_size_mb": round(index_mb, 4),
        })
        print(f"[PostGIS] Tier {tier:>6}: ingest={ingest_ms:.1f}ms | index={index_ms:.1f}ms | data={data_mb:.3f}MB | idx={index_mb:.3f}MB")

        # Queries Q1-Q4
        queries = {
            "Q1": lambda t=table: (
                cur.execute(
                    f"SELECT id FROM {t} WHERE ST_DWithin(geom::geography, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s);",
                    (REF_LON, REF_LAT, RADIUS_M_Q1),
                ),
                cur.fetchall(),
            )[1],
            "Q2": lambda t=table: (
                cur.execute(
                    f"SELECT id FROM {t} ORDER BY geom <-> ST_SetSRID(ST_MakePoint(%s, %s), 4326) LIMIT 10;",
                    (REF_LON, REF_LAT),
                ),
                cur.fetchall(),
            )[1],
            "Q3": lambda t=table: (
                cur.execute(
                    f"SELECT p.id FROM {t} p JOIN admin_boundaries b ON b.id = %s WHERE ST_Within(p.geom, b.geom);",
                    (fence_id,),
                ),
                cur.fetchall(),
            )[1],
            "Q4": lambda t=table: (
                cur.execute(
                    f"SELECT id FROM {t} WHERE amenity = 'restaurant' AND ST_DWithin(geom::geography, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s);",
                    (REF_LON, REF_LAT, RADIUS_M_Q4),
                ),
                cur.fetchall(),
            )[1],
        }

        for q_name, q_fn in queries.items():
            metrics = measure_query(q_fn)
            query_rows.append({"database": "PostgreSQL/PostGIS", "tier": tier, "query": q_name, **metrics})
            print(f"  {q_name}: mean={metrics['mean_ms']}ms | p95={metrics['p95_ms']}ms | qps={metrics['qps']} | count={metrics['result_count']}")

    cur.close()
    conn.close()


def run_mongodb(ingestion_rows, query_rows):
    print("\n=== Running MongoDB ===")
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB]

    # Load admin boundaries
    db.admin_boundaries.drop()
    with open(DATA_DIR / "admin_boundaries.json", "r", encoding="utf-8") as f:
        boundaries = json.load(f)
    db.admin_boundaries.insert_many(boundaries)
    db.admin_boundaries.create_index([("geometry", GEOSPHERE)])

    fence = db.admin_boundaries.find_one({"district_name": {"$regex": "Petaling", "$options": "i"}})
    if not fence:
        fence = db.admin_boundaries.find_one()
    print(f"Q3 Geofence: {fence['district_name']} (id={fence['id']})")
    ref_point = {"type": "Point", "coordinates": [REF_LON, REF_LAT]}

    for tier in TIERS:
        col_name = f"pois_{tier}"
        col = db[col_name]
        col.drop()

        with open(DATA_DIR / f"pois_{tier}.json", "r", encoding="utf-8") as f:
            pois = json.load(f)

        # Ingestion time
        t0 = time.perf_counter()
        col.insert_many(pois)
        ingest_ms = (time.perf_counter() - t0) * 1000.0

        # Index build time
        t0 = time.perf_counter()
        col.create_index([("location", GEOSPHERE)])
        col.create_index([("amenity", 1)])
        index_ms = (time.perf_counter() - t0) * 1000.0

        # Storage sizes (MB)
        stats = db.command("collStats", col_name)
        data_mb = stats.get("size", 0) / (1024.0 * 1024.0)
        index_mb = stats.get("totalIndexSize", 0) / (1024.0 * 1024.0)

        ingestion_rows.append({
            "database": "MongoDB",
            "tier": tier,
            "ingestion_time_ms": round(ingest_ms, 2),
            "index_build_time_ms": round(index_ms, 2),
            "data_size_mb": round(data_mb, 4),
            "index_size_mb": round(index_mb, 4),
        })
        print(f"[MongoDB] Tier {tier:>6}: ingest={ingest_ms:.1f}ms | index={index_ms:.1f}ms | data={data_mb:.3f}MB | idx={index_mb:.3f}MB")

        queries = {
            "Q1": lambda c=col: list(c.find({
                "location": {"$nearSphere": {"$geometry": ref_point, "$maxDistance": RADIUS_M_Q1}}
            }, {"id": 1})),
            "Q2": lambda c=col: list(c.find({
                "location": {"$nearSphere": {"$geometry": ref_point}}
            }, {"id": 1}).limit(10)),
            "Q3": lambda c=col: list(c.find({
                "location": {"$geoWithin": {"$geometry": fence["geometry"]}}
            }, {"id": 1})),
            "Q4": lambda c=col: list(c.find({
                "amenity": "restaurant",
                "location": {"$nearSphere": {"$geometry": ref_point, "$maxDistance": RADIUS_M_Q4}},
            }, {"id": 1})),
        }

        for q_name, q_fn in queries.items():
            metrics = measure_query(q_fn)
            query_rows.append({"database": "MongoDB", "tier": tier, "query": q_name, **metrics})
            print(f"  {q_name}: mean={metrics['mean_ms']}ms | p95={metrics['p95_ms']}ms | qps={metrics['qps']} | count={metrics['result_count']}")

    client.close()


def write_csv(path, fieldnames, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved: {path}")


if __name__ == "__main__":
    ingestion_rows = []
    query_rows = []

    run_postgis(ingestion_rows, query_rows)
    run_mongodb(ingestion_rows, query_rows)

    write_csv(
        BASE_DIR / "ingestion_index_metrics.csv",
        ["database", "tier", "ingestion_time_ms", "index_build_time_ms", "data_size_mb", "index_size_mb"],
        ingestion_rows,
    )
    write_csv(
        BASE_DIR / "query_benchmark_results.csv",
        ["database", "tier", "query", "mean_ms", "p95_ms", "p99_ms", "qps", "result_count"],
        query_rows,
    )
    print("\nAll benchmarks finished and both CSV files saved!")