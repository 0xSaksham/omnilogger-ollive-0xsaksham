import os
import json
import time
import redis
from db import get_connection, init_db

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")
r = redis.Redis.from_url(REDIS_URL)

def process_logs():
    print("Inference ingestion worker started...")
    init_db()

    while True:
        try:
            payload_data = r.blpop("inference_logs_queue", timeout=5)
            if not payload_data:
                continue

            _, message_json = payload_data
            log_data = json.loads(message_json)

            conv_id = log_data["conversation_id"]
            provider = log_data["provider"]
            model = log_data["model"]
            latency_ms = log_data["latency_ms"]
            prompt_tokens = log_data["prompt_tokens"]
            completion_tokens = log_data["completion_tokens"]
            status = log_data["status"]
            error_message = log_data.get("error_message")
            full_input = log_data["full_input"]
            full_output = log_data["full_output"]
            input_preview = log_data["input_preview"]
            output_preview = log_data["output_preview"]

            with get_connection() as conn:
                with conn.cursor() as cur:
                    # 1. Upsert conversation registry
                    cur.execute("""
                        INSERT INTO conversations (id, title)
                        VALUES (%s, %s)
                        ON CONFLICT (id) DO NOTHING;
                    """, (conv_id, f"Chat Session {conv_id[:8]}"))

                    # 2. Store redacted prompt
                    if full_input:
                        cur.execute("""
                            INSERT INTO messages (conversation_id, role, content)
                            VALUES (%s, %s, %s);
                        """, (conv_id, "user", full_input))

                    # 3. Store redacted output
                    if status == "SUCCESS" and full_output:
                        cur.execute("""
                            INSERT INTO messages (conversation_id, role, content)
                            VALUES (%s, %s, %s);
                        """, (conv_id, "assistant", full_output))

                    # 4. Insert telemetry metrics
                    cur.execute("""
                        INSERT INTO inference_logs (
                            conversation_id, provider, model, latency_ms,
                            prompt_tokens, completion_tokens, status, error_message,
                            input_preview, output_preview
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                    """, (
                        conv_id, provider, model, latency_ms,
                        prompt_tokens, completion_tokens, status, error_message,
                        input_preview, output_preview
                    ))

            print(f"[Worker SUCCESS] Processed telemetry for conversation: {conv_id}")
        except Exception as e:
            print(f"[Worker ERROR] Processing failure: {e}")
            time.sleep(2)

if __name__ == "__main__":
    process_logs()
