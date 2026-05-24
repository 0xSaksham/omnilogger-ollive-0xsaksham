import time
import requests
import threading
import tiktoken
from typing import Generator, Dict, Any
from sdk.pii import redact_pii

class LLMTracker:
    def __init__(self, ingestion_url: str = "http://localhost:8000/v1/logs"):
        self.ingestion_url = ingestion_url

    def _send_log_async(self, log_data: Dict[str, Any]):
        """Dispatches metadata asynchronously to prevent blocking inference execution."""
        def post():
            try:
                requests.post(self.ingestion_url, json=log_data, timeout=5)
            except Exception as e:
                # Fall back to logging to stdout in production environments
                print(f"[SDK Telemetry Error] Failed to dispatch log: {e}")
        threading.Thread(target=post, daemon=True).start()

    def _extract_chunk_text(self, provider: str, chunk: Any) -> str:
        try:
            if provider == "openai":
                return chunk.choices[0].delta.content or ""
            elif provider == "mock":
                return chunk
        except Exception:
            return ""
        return ""

    def track_stream(
        self,
        provider: str,
        model: str,
        conversation_id: str,
        prompt: str,
        stream_generator: Generator
    ):
        """Intercepts stream segments to track live tokens and latencies."""
        redacted_prompt = redact_pii(prompt)
        start_time = time.time()

        # Estimate prompt tokens
        try:
            encoding = tiktoken.get_encoding("cl100k_base")
            prompt_tokens = len(encoding.encode(prompt))
        except Exception:
            prompt_tokens = len(prompt.split())  # simple fallback

        collected_chunks = []
        try:
            for chunk in stream_generator:
                text = self._extract_chunk_text(provider, chunk)
                collected_chunks.append(text)
                yield chunk
        except Exception as e:
            latency = (time.time() - start_time) * 1000
            self._send_log_async({
                "conversation_id": conversation_id,
                "provider": provider,
                "model": model,
                "latency_ms": latency,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": 0,
                "status": "ERROR",
                "error_message": str(e),
                "input_preview": redacted_prompt[:200],
                "output_preview": "",
                "full_input": redacted_prompt,
                "full_output": ""
            })
            raise e
        else:
            latency = (time.time() - start_time) * 1000
            full_response = "".join(collected_chunks)
            redacted_output = redact_pii(full_response)

            try:
                completion_tokens = len(encoding.encode(full_response))
            except Exception:
                completion_tokens = len(full_response.split())

            self._send_log_async({
                "conversation_id": conversation_id,
                "provider": provider,
                "model": model,
                "latency_ms": latency,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "status": "SUCCESS",
                "error_message": None,
                "input_preview": redacted_prompt[:200],
                "output_preview": redacted_output[:200],
                "full_input": redacted_prompt,
                "full_output": redacted_output
            })
