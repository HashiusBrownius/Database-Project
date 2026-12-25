import json
from pathlib import Path
import psycopg2
from psycopg2.extras import execute_values
from pymongo import MongoClient, GEOSPHERE

# === CONFIG ===
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "prepared_data"
TIERS = [100, 1000, 10000, 100000]

PG_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "dbname": "spatial_bench",   # make sure this DB exists in pgAdmin 4 with PostGIS enabled
    "user": "postgres",
    "password": "your_password_here",  # replace with your PostgreSQL password
}
MONGO_URI = "mongodb://localhost:27017/"
MONGO_DB = "spatial_bench"

def load_postgis():
    print("\n--- Loading PostgreSQL / PostGIS ---")
    conn = psycopg2.connect(**PG_CONFIG)
    cur = conn.cursor()
    cur.execute("CREATE EXTENSION IF NOT EXISTS postgis;")

    # Admin boundaries table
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
        """
        INSERT INTO admin_boundaries (id, district_name, geom)
        VALUES %s
        """,
        boundary_rows,
        template="(%s, %s, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))",
    )
    cur.execute("CREATE INDEX idx_admin_geom ON admin_boundaries USING GIST (geom);")
    print(f"Loaded {len(boundaries)} boundaries + GiST index.")

    # POI scaling tiers
    for tier in TIERS:
        table = f"pois_{tier}"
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
        with open(DATA_DIR / f"pois_{tier}.json", "r", encoding="utf-8") as f:
            pois = json.load(f)

        rows = [
            (
                p["id"], p["name"], p["amenity"], p["shop"], p["tourism"],
                p["location"]["coordinates"][0], p["location"]["coordinates"][1],
            )
            for p in pois
        ]
        execute_values(
            cur,
            f"INSERT INTO {table} (id, name, amenity, shop, tourism, geom) VALUES %s",
            rows,
            template="(%s, %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))",
            page_size=2000,
        )
        cur.execute(f"CREATE INDEX idx_{table}_geom ON {table} USING GIST (geom);")
        conn.commit()
        print(f"Loaded {table} ({len(pois)} rows) + GiST index.")

    cur.close()
    conn.close()


def load_mongodb():
    print("\n--- Loading MongoDB ---")
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB]

    # Admin boundaries collection
    db.admin_boundaries.drop()
    with open(DATA_DIR / "admin_boundaries.json", "r", encoding="utf-8") as f:
        boundaries = json.load(f)
    db.admin_boundaries.insert_many(boundaries)
    db.admin_boundaries.create_index([("geometry", GEOSPHERE)])
    print(f"Loaded {len(boundaries)} boundaries + 2dsphere index.")

    # POI scaling tiers
    for tier in TIERS:
        col_name = f"pois_{tier}"
        col = db[col_name]
        col.drop()
        with open(DATA_DIR / f"pois_{tier}.json", "r", encoding="utf-8") as f:
            pois = json.load(f)
        col.insert_many(pois)
        col.create_index([("location", GEOSPHERE)])
        print(f"Loaded {col_name} ({len(pois)} docs) + 2dsphere index.")

    client.close()

if __name__ == "__main__":
    load_postgis()
    load_mongodb()
    print("\nAll data loaded successfully.")