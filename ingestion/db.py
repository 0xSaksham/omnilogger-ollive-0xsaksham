import os
from psycopg2 import pool
from contextlib import contextmanager

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgrespassword@localhost:5432/llm_logs")

# Connection pool setup
db_pool = pool.ThreadedConnectionPool(1, 20, dsn=DATABASE_URL)

@contextmanager
def get_connection():
    conn = db_pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        db_pool.putconn(conn)

def init_db():
    with get_connection() as conn:
        with conn.cursor() as cur:
            # Enable pgcrypto if uuid auto-generation is needed
            cur.execute("CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\";")

            # Conversations schema
            cur.execute("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id VARCHAR(255) PRIMARY KEY,
                    title VARCHAR(255),
                    status VARCHAR(50) DEFAULT 'active',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            # Chat messages schema
            cur.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
                    conversation_id VARCHAR(255) REFERENCES conversations(id) ON DELETE CASCADE,
                    role VARCHAR(50) NOT NULL,
                    content TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            # Telemetry metrics schema
            cur.execute("""
                CREATE TABLE IF NOT EXISTS inference_logs (
                    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
                    conversation_id VARCHAR(255) REFERENCES conversations(id) ON DELETE CASCADE,
                    provider VARCHAR(100) NOT NULL,
                    model VARCHAR(100) NOT NULL,
                    latency_ms FLOAT NOT NULL,
                    prompt_tokens INT NOT NULL,
                    completion_tokens INT NOT NULL,
                    status VARCHAR(50) NOT NULL,
                    error_message TEXT,
                    input_preview TEXT,
                    output_preview TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
