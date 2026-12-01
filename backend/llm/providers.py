from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Provider:
    base_url: str = ""
    model: str = ""
    key_env: str = ""
    prefix: str = ""
    token_field: str = "max_tokens"
    requires_key: bool = True

    def runtime_options(self, name: str, provider_thinking: bool | None) -> dict:
        if name == "deepseek":
            return {"thinking": {"type": "disabled"}}
        if name == "qwen" and provider_thinking is not None:
            return {"enable_thinking": provider_thinking}
        return {}


PROVIDERS = {
    "deepseek": Provider("https://api.deepseek.com", "deepseek-flash", "DEEPSEEK_API_KEY", "DEEPSEEK"),
    "openai": Provider("https://api.openai.com/v1", key_env="OPENAI_API_KEY", prefix="OPENAI",
                       token_field="max_completion_tokens"),
    "qwen": Provider(key_env="DASHSCOPE_API_KEY", prefix="QWEN"),
    "ollama": Provider("http://127.0.0.1:11434/v1", prefix="OLLAMA", requires_key=False),
    "openai-compatible": Provider(key_env="LLM_API_KEY", prefix="LLM"),
    "demo": Provider(),
}


def validate_base_url(url: str) -> str:
    parsed = urlsplit(url)
    loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        not parsed.hostname or parsed.username is not None or parsed.password is not None
        or parsed.query or parsed.fragment or any(char.isspace() for char in url)
        or (parsed.scheme != "https" and not (parsed.scheme == "http" and loopback))
        or parsed.path.rstrip("/").endswith("/chat/completions")
    ):
        raise ValueError("Model base URL must be an HTTPS API base or a local HTTP API base")
    return url.rstrip("/")
