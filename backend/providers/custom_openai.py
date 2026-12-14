"""Custom OpenAI-compatible endpoint provider."""

import httpx

from .errors import describe_exception
from typing import List, Dict, Any, Optional
from .base import LLMProvider
from .temperature import add_temperature_if_supported
from ..settings import get_settings


class CustomOpenAIProvider(LLMProvider):
    """Provider for any OpenAI-compatible API endpoint."""

    def _get_config(self) -> tuple[str, str, str]:
        """Get custom endpoint configuration."""
        settings = get_settings()
        name = settings.custom_endpoint_name or "Custom"
        url = settings.custom_endpoint_url or ""
        from ..credentials import get_api_key
        api_key = get_api_key("custom_endpoint")
        return name, url, api_key

    async def query(
        self,
        model_id: str,
        messages: List[Dict[str, str]],
        timeout: float = 120.0,
        temperature: float = 0.7,
        *,
        conversation_id: Optional[str] = None,
        stage: Optional[str] = None,
        deep_research: bool = False,
        ephemeral: bool = False,
    ) -> Dict[str, Any]:
        name, base_url, api_key = self._get_config()

        if not base_url:
            return {"error": True, "error_message": f"{name} endpoint URL not configured"}

        # Strip prefix if present
        model = model_id.removeprefix("custom:")

        # Normalize URL
        if base_url.endswith('/'):
            base_url = base_url[:-1]

        try:
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            if conversation_id:
                headers["X-Counsel-Conversation-Id"] = str(conversation_id)
            if stage:
                headers["X-Counsel-Stage"] = str(stage)
            if stage in ("stage2", "stage3", "utility"):
                headers["X-Counsel-Research"] = "0"
            elif deep_research:
                headers["X-Counsel-Research"] = "1"
            if ephemeral:
                headers["X-Counsel-Ephemeral"] = "1"
            if timeout and timeout > 0:
                headers["X-Counsel-Timeout"] = str(int(timeout))

            async with httpx.AsyncClient(timeout=timeout) as client:
                payload = add_temperature_if_supported(
                    {
                        "model": model,
                        "messages": messages,
                    },
                    model,
                    "custom",
                    temperature,
                )
                response = await client.post(
                    f"{base_url}/chat/completions",
                    headers=headers,
                    json=payload
                )

                if response.status_code != 200:
                    return {
                        "error": True,
                        "error_message": f"{name} API error: {response.status_code} - {response.text}"
                    }

                data = response.json()
                content = data["choices"][0]["message"]["content"]
                return {"content": content, "usage": data.get("usage"), "error": False}

        except httpx.TimeoutException:
            return {"error": True, "error_message": f"Request timed out after {int(timeout)}s — {name} did not respond"}
        except httpx.ConnectError:
            return {"error": True, "error_message": f"Connection failed — check the {name} endpoint URL"}
        except Exception as e:
            return {"error": True, "error_message": describe_exception(e, timeout)}

    async def get_models(self) -> List[Dict[str, Any]]:
        name, base_url, api_key = self._get_config()

        if not base_url:
            return []

        # Normalize URL
        if base_url.endswith('/'):
            base_url = base_url[:-1]

        try:
            headers = {}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"

            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    f"{base_url}/models",
                    headers=headers
                )

                if response.status_code != 200:
                    return []

                data = response.json()
                models = []

                for model in data.get("data", []):
                    model_id = model.get("id", "")
                    if not model_id:
                        continue

                    mid = model_id.lower()
                    # Filter out non-chat models
                    if any(x in mid for x in ["embed", "whisper", "tts", "dall-e", "audio", "transcribe"]):
                        continue

                    models.append({
                        "id": f"custom:{model_id}",
                        "name": f"{model_id} [{name}]",
                        "provider": name
                    })

                return sorted(models, key=lambda x: x["name"])

        except Exception:
            return []

    async def validate_connection(self, url: str, api_key: str = "") -> Dict[str, Any]:
        """Validate connection to a custom endpoint."""
        if not url:
            return {"success": False, "message": "URL is required"}

        # Normalize URL
        if url.endswith('/'):
            url = url[:-1]

        try:
            headers = {}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"

            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    f"{url}/models",
                    headers=headers
                )

                if response.status_code == 200:
                    data = response.json()
                    model_count = len(data.get("data", []))
                    return {
                        "success": True,
                        "message": f"Connected successfully. Found {model_count} models."
                    }
                elif response.status_code == 401:
                    return {"success": False, "message": "Authentication failed. Check your API key."}
                else:
                    return {"success": False, "message": f"API error: {response.status_code}"}

        except httpx.ConnectError:
            return {"success": False, "message": "Connection failed. Check the URL."}
        except httpx.TimeoutException:
            return {"success": False, "message": "Connection timed out."}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def is_local_bridge(self) -> bool:
        """True when custom endpoint points at a local loopback bridge (e.g. agy-openai-bridge)."""
        _, base_url, _ = self._get_config()
        url = (base_url or "").strip().lower()
        return url.startswith("http://127.0.0.1") or url.startswith("http://localhost")

    async def preflight_check(self, model_id: str, timeout: float = 5.0) -> Optional[str]:
        """Lightweight availability check via GET /models without burning a completion or CLI session."""
        name, base_url, api_key = self._get_config()
        if not base_url:
            return f"{name} endpoint URL not configured"
        base_url = base_url.rstrip("/")
        target_model = model_id.removeprefix("custom:")
        headers = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.get(f"{base_url}/models", headers=headers)
            if resp.status_code == 401:
                return f"{name} authentication failed (HTTP 401)"
            if resp.status_code >= 400:
                return f"{name} preflight failed (HTTP {resp.status_code})"
            data = resp.json()
            ids = {
                str(item.get("id", "")).strip()
                for item in (data.get("data") or [])
                if isinstance(item, dict) and item.get("id")
            }
            if ids and target_model and target_model not in ids:
                return f"Model '{target_model}' not found on {name} endpoint"
            return None
        except httpx.TimeoutException:
            return None  # Let the full run timeout handle slow endpoints
        except httpx.ConnectError:
            return f"Connection failed — {name} endpoint ({base_url}) is unreachable"
        except Exception as exc:
            return f"{name} preflight failed: {exc}"

    async def cleanup_session(self, conversation_id: Optional[str]) -> None:
        """Best-effort cleanup for bridges (like agy-openai-bridge) that pool CLI sessions."""
        if not conversation_id:
            return
        _, base_url, api_key = self._get_config()
        if not base_url:
            return
        base_url = base_url.rstrip("/")
        headers = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.delete(f"{base_url}/sessions/{conversation_id}", headers=headers)
        except Exception:
            pass

    async def validate_key(self, api_key: str) -> Dict[str, Any]:
        """Validate using stored URL."""
        _, base_url, _ = self._get_config()
        return await self.validate_connection(base_url, api_key)
