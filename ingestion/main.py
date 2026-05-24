import os
import psycopg2
from fastapi import FastAPI, HTTPException
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel
from typing import Optional
import redis

app = FastAPI(title="LLM Log Ingestion & Observability Service")

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")
r = redis.Redis.from_url(REDIS_URL)

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgrespassword@db:5432/llm_logs")

class InferenceLogPayload(BaseModel):
    conversation_id: str
    provider: str
    model: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    status: str
    error_message: Optional[str] = None
    input_preview: str
    output_preview: str
    full_input: str
    full_output: str

@app.post("/v1/logs", status_code=202)
async def ingest_log(payload: InferenceLogPayload):
    try:
        # Event queue ingestion (decoupled path)
        r.rpush("inference_logs_queue", payload.model_dump_json())
        return {"status": "accepted", "message": "Log successfully queued"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/v1/conversations")
async def get_conversations():
    try:
        conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
        with conn.cursor() as cur:
            cur.execute("SELECT id, title, status, created_at FROM conversations ORDER BY created_at DESC;")
            rows = cur.fetchall()
        conn.close()
        return rows
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/v1/conversations/{conv_id}/messages")
async def get_messages(conv_id: str):
    try:
        conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
        with conn.cursor() as cur:
            cur.execute("""
                SELECT role, content, created_at
                FROM messages
                WHERE conversation_id = %s
                ORDER BY created_at ASC;
            """, (conv_id,))
            rows = cur.fetchall()
        conn.close()
        return rows
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/v1/conversations/{conv_id}/cancel")
async def cancel_conversation(conv_id: str):
    try:
        conn = psycopg2.connect(DATABASE_URL)
        with conn.cursor() as cur:
            cur.execute("UPDATE conversations SET status = 'cancelled' WHERE id = %s;", (conv_id,))
        conn.commit()
        conn.close()
        return {"status": "success", "message": f"Conversation {conv_id} marked as cancelled"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/v1/analytics/dashboard")
async def get_analytics():
    try:
        conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
        with conn.cursor() as cur:
            # 1. Throughput rates
            cur.execute("""
                SELECT date_trunc('hour', created_at) as hour, COUNT(*) as request_count
                FROM inference_logs
                WHERE created_at >= NOW() - INTERVAL '24 hours'
                GROUP BY hour ORDER BY hour ASC;
            """)
            throughput = cur.fetchall()

            # 2. Avg performance metrics by variant
            cur.execute("""
                SELECT provider, model, AVG(latency_ms) as avg_latency, COUNT(*) as count
                FROM inference_logs GROUP BY provider, model;
            """)
            latencies = cur.fetchall()

            # 3. Aggregated failure rates
            cur.execute("""
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN status = 'ERROR' THEN 1 ELSE 0 END) as errors,
                    COALESCE((SUM(CASE WHEN status = 'ERROR' THEN 1 ELSE 0 END)::float / NULLIF(COUNT(*), 0)) * 100, 0) as error_rate
                FROM inference_logs;
            """)
            errors = cur.fetchone()

        conn.close()
        return {"throughput": throughput, "latencies": latencies, "error_rate": errors}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
