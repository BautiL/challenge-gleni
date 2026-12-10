"""Agent profile: the LLM configuration and the capabilities it may enable."""

from dataclasses import dataclass, field
from typing import Iterable

from ..enums import Scope
from .tools import ToolCapability


@dataclass
class AgentProfile:
    """Configuration of the assistant: prompt, model, sampling and enabled capabilities."""

    name: str
    system_prompt: str
    model_name: str
    id: int | None = None
    temperature: float = 0.7
    capabilities: list[ToolCapability] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not 0.0 <= self.temperature <= 2.0:
            raise ValueError(f"temperature must be between 0 and 2, got {self.temperature}")

    def get_allowed_capabilities(self, user_scopes: Iterable[Scope]) -> list[ToolCapability]:
        """Capabilities enabled on this profile that ``user_scopes`` authorize."""
        return [
            capability
            for capability in self.capabilities
            if capability.is_authorized(user_scopes)
        ]
