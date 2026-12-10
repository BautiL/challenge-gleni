"""Domain layer.

Framework-agnostic building blocks for the pet adoption assistant: enums,
value objects, entities, read models and the ports (interfaces) that the
application layer depends on. Nothing here may import FastAPI, LangChain or
any other infrastructure concern.
"""

from .adoption import (
    AdopterContext,
    AdoptionCenter,
    CareGuideline,
    GeoLocation,
    HouseholdProfile,
    SocialAdoptionAccount,
)
from .conversational import (
    AgentProfile,
    Conversation,
    LLMStreamCompleted,
    LLMStreamEvent,
    LLMTextDelta,
    LLMToolCall,
    Message,
    TokenUsage,
    ToolCapability,
    ToolExecutionContext,
    ToolExecutionResult,
    ToolInvocation,
)
from .enums import (
    ConversationStatus,
    DwellingType,
    Role,
    Scope,
    SocialPlatform,
    Species,
    ToolInvocationStatus,
)
from .exceptions import (
    AdoptionCenterProviderError,
    AgentProfileNotFoundError,
    ConversationAccessDeniedError,
    ConversationNotFoundError,
    DomainError,
    InvalidToolArgumentsError,
    LLMProviderError,
    ToolExecutionError,
)
from .ports import (
    AdoptionCenterFinderPort,
    AgentProfileRepository,
    ConversationRepository,
    LLMPort,
    PetCareKnowledgePort,
    SocialAccountRepository,
    ToolExecutorPort,
    UnitOfWork,
)

__all__ = [
    "AdopterContext",
    "AdoptionCenter",
    "AdoptionCenterFinderPort",
    "AdoptionCenterProviderError",
    "AgentProfile",
    "AgentProfileNotFoundError",
    "AgentProfileRepository",
    "CareGuideline",
    "Conversation",
    "ConversationAccessDeniedError",
    "ConversationNotFoundError",
    "ConversationRepository",
    "ConversationStatus",
    "DomainError",
    "DwellingType",
    "GeoLocation",
    "HouseholdProfile",
    "InvalidToolArgumentsError",
    "LLMPort",
    "LLMProviderError",
    "LLMStreamCompleted",
    "LLMStreamEvent",
    "LLMTextDelta",
    "LLMToolCall",
    "Message",
    "PetCareKnowledgePort",
    "Role",
    "Scope",
    "SocialAccountRepository",
    "SocialAdoptionAccount",
    "SocialPlatform",
    "Species",
    "TokenUsage",
    "ToolCapability",
    "ToolExecutionContext",
    "ToolExecutionError",
    "ToolExecutionResult",
    "ToolExecutorPort",
    "ToolInvocation",
    "ToolInvocationStatus",
    "UnitOfWork",
]
