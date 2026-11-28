def create_ngo_schools_table(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS ngo_schools (
            facility_id VARCHAR PRIMARY KEY,
            ngo_id VARCHAR,
            name VARCHAR,
            facility_type VARCHAR,
            latitude DOUBLE,
            longitude DOUBLE,
            source VARCHAR,
            metadata JSON,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
