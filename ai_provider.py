from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import requests


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


CONFIG_FILE = _base_dir() / "config" / "api_keys.json"

PROVIDER_KEYS = {
    "gemini": "gemini_api_key",
    "openai": "openai_api_key",
    "anthropic": "anthropic_api_key",
}
PROVIDER_ENV_KEYS = {
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "openai": ("OPENAI_API_KEY",),
    "anthropic": ("ANTHROPIC_API_KEY",),
}
DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-latest",
}


class TextResponse:
    def __init__(self, text: str):
        self.text = text


class TextModel:
    def __init__(
        self,
        provider: str,
        model_name: str,
        api_key: str,
        system_instruction: str | None = None,
    ):
        self.provider = provider
        self.model_name = model_name
        self.api_key = api_key
        self.system_instruction = system_instruction

    def generate_content(self, contents: Any, **kwargs: Any) -> TextResponse:
        prompt = _text_content(contents)
        system_instruction = kwargs.pop("system_instruction", None)
        if system_instruction is None:
            system_instruction = self.system_instruction
        generation_config = kwargs.pop("generation_config", None)
        temperature = kwargs.pop("temperature", None)
        if generation_config is not None:
            temperature = _config_value(generation_config, "temperature", temperature)

        if self.provider == "gemini":
            payload: dict[str, Any] = {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            }
            if system_instruction:
                payload["systemInstruction"] = {
                    "parts": [{"text": str(system_instruction)}]
                }
            generation: dict[str, Any] = {}
            if temperature is not None:
                generation["temperature"] = temperature
            max_tokens = _config_value(generation_config, "max_output_tokens")
            if max_tokens is not None:
                generation["maxOutputTokens"] = max_tokens
            if generation:
                payload["generationConfig"] = generation
            response = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.model_name}:generateContent",
                headers={"x-goog-api-key": self.api_key},
                json=payload,
                timeout=60,
            )
            data = _response_json(response)
            candidates = data.get("candidates") or []
            parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            text = "".join(str(part.get("text", "")) for part in parts)
        elif self.provider == "openai":
            messages = []
            if system_instruction:
                messages.append({"role": "system", "content": str(system_instruction)})
            messages.append({"role": "user", "content": prompt})
            body: dict[str, Any] = {"model": self.model_name, "messages": messages}
            if temperature is not None:
                body["temperature"] = temperature
            response = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=body,
                timeout=60,
            )
            data = _response_json(response)
            try:
                text = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError) as exc:
                raise RuntimeError("OpenAI returned no text response.") from exc
        else:
            body = {"model": self.model_name, "max_tokens": 4096, "messages": [
                {"role": "user", "content": prompt}
            ]}
            if system_instruction:
                body["system"] = str(system_instruction)
            if temperature is not None:
                body["temperature"] = temperature
            response = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=body,
                timeout=60,
            )
            data = _response_json(response)
            text = "".join(
                str(part.get("text", ""))
                for part in data.get("content", [])
                if part.get("type") == "text"
            )

        if not isinstance(text, str) or not text.strip():
            raise RuntimeError(f"{self.provider.capitalize()} returned an empty response.")
        return TextResponse(text.strip())


def _config_value(config: Any, name: str, default: Any = None) -> Any:
    if isinstance(config, dict):
        return config.get(name, default)
    return getattr(config, name, default) if config is not None else default


def _text_content(contents: Any) -> str:
    if isinstance(contents, str):
        return contents
    if isinstance(contents, (list, tuple)) and all(
        isinstance(part, str) for part in contents
    ):
        return "\n".join(contents)
    raise TypeError("The selected text provider accepts text-only prompts.")


def _response_json(response: requests.Response) -> dict[str, Any]:
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise RuntimeError("AI provider returned an invalid response.")
    if "error" in data:
        error = data["error"]
        message = error.get("message", str(error)) if isinstance(error, dict) else str(error)
        raise RuntimeError(f"AI provider request failed: {message}")
    return data


def load_config() -> dict[str, Any]:
    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as config_file:
            config = json.load(config_file)
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not read AI provider configuration: {exc}") from exc
    if not isinstance(config, dict):
        raise RuntimeError("AI provider configuration must be a JSON object.")
    return config


def get_provider() -> str:
    provider = str(load_config().get("text_provider", "gemini")).strip().lower()
    if provider not in PROVIDER_KEYS:
        raise RuntimeError(f"Unsupported text provider configured: {provider}")
    return provider


def get_api_key(provider: str) -> str:
    if provider not in PROVIDER_KEYS:
        raise ValueError(f"Unsupported AI provider: {provider}")
    for env_name in PROVIDER_ENV_KEYS[provider]:
        value = os.getenv(env_name, "").strip()
        if value:
            return value
    value = load_config().get(PROVIDER_KEYS[provider], "")
    return value.strip() if isinstance(value, str) else ""


def is_provider_configured(provider: str, config: dict[str, Any] | None = None) -> bool:
    if provider not in PROVIDER_KEYS:
        return False
    if any(os.getenv(name, "").strip() for name in PROVIDER_ENV_KEYS[provider]):
        return True
    values = config if config is not None else load_config()
    key = values.get(PROVIDER_KEYS[provider], "")
    return isinstance(key, str) and bool(key.strip())


def get_text_model(
    model_name: str | None = None,
    system_instruction: str | None = None,
) -> TextModel:
    provider = get_provider()
    api_key = get_api_key(provider)
    if not api_key:
        raise RuntimeError(
            f"No API key configured for the selected text provider ({provider})."
        )
    config = load_config()
    configured_model = config.get(f"{provider}_model", "")
    chosen_model = model_name if provider == "gemini" and model_name else (
        configured_model if isinstance(configured_model, str) and configured_model.strip()
        else DEFAULT_MODELS[provider]
    )
    return TextModel(provider, chosen_model, api_key, system_instruction)
