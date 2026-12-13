"""OpenCode Free ACP, using only Hermes's documented provider interface."""
from providers import register_provider
from providers.base import ProviderProfile

from .constants import DEFAULT_MODEL, FREE_MODELS, REASONING_EFFORTS, VERSION, opencode_command


class OpenCodeFreeProfile(ProviderProfile):
    def create_client(self, **client_kwargs):
        from .acp_client import OpenCodeFreeClient

        if not client_kwargs.get("command") and not client_kwargs.get("acp_command"):
            client_kwargs["command"] = opencode_command()
        if not client_kwargs.get("args") and not client_kwargs.get("acp_args"):
            client_kwargs["args"] = ["acp"]
        return OpenCodeFreeClient(**client_kwargs)

    def fetch_models(self, *, api_key=None, base_url=None, timeout=15.0):
        client = self.create_client()
        try:
            offered = set(client.list_models(timeout_seconds=timeout))
            return [model for model in FREE_MODELS if model in offered]
        except (OSError, RuntimeError, TimeoutError, ValueError):
            return None
        finally:
            client.close()

    def supported_reasoning_efforts(self, model):
        return REASONING_EFFORTS.get(model, ())

    def build_api_kwargs_extras(self, *, model=None, reasoning_config=None, **context):
        if isinstance(reasoning_config, dict):
            effort = "none" if reasoning_config.get("enabled") is False else reasoning_config.get("effort")
            if effort in self.supported_reasoning_efforts(model):
                return {}, {"reasoning_effort": effort}
        return {}, {}

    def get_model_context_length(self, model):
        return 131072 if model in FREE_MODELS else None


profile = OpenCodeFreeProfile(
    name="opencode-free-acp",
    display_name="OpenCode Free (ACP)",
    description=f"Real OpenCode CLI, Hermes-owned tools, curated free models (bridge {VERSION})",
    auth_type="external_process",
    api_mode="chat_completions",
    base_url="acp://opencode-free",
    process_command=opencode_command(),
    process_args=("acp",),
    process_command_env_vars=("HERMES_OPENCODE_ACP_COMMAND",),
    supports_health_check=False,
    fallback_models=FREE_MODELS,
    default_aux_model=DEFAULT_MODEL,
    model_capabilities={model: {
        "context_window": 131072,
        "supports_tools": True,
        "supports_vision": False,
        "supports_reasoning": model in REASONING_EFFORTS,
        **({"reasoning_efforts": list(REASONING_EFFORTS[model])} if model in REASONING_EFFORTS else {}),
    } for model in FREE_MODELS},
)
register_provider(profile)
