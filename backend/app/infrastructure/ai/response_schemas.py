"""Validated schemas for final answers and automatic conversation summaries."""

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, field_validator

from app.domain import LLMResponseSchema


class SourceCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    url: str

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        TypeAdapter(HttpUrl).validate_python(value)
        return value


class FinalAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1)
    sources: list[SourceCitation] = Field(max_length=20)


class ConversationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=500)


FINAL_RESPONSE_SCHEMA = LLMResponseSchema(
    name="final_answer",
    schema={
        "type": "object",
        "properties": {
            "answer": {"type": "string", "minLength": 1},
            "sources": {
                "type": "array",
                "maxItems": 20,
                "items": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "minLength": 1},
                        "url": {
                            "type": "string",
                            "description": (
                                "URL exacta devuelta por la herramienta externa."
                            ),
                        },
                    },
                    "required": ["title", "url"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["answer", "sources"],
        "additionalProperties": False,
    },
)

SUMMARY_SCHEMA = LLMResponseSchema(
    name="conversation_summary",
    schema={
        "type": "object",
        "properties": {
            "summary": {
                "type": "string",
                "minLength": 1,
                "maxLength": 500,
            }
        },
        "required": ["summary"],
        "additionalProperties": False,
    },
)

