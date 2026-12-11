"""Validate citations against sources returned by executed tools."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from app.domain import ToolInvocation
from app.domain.exceptions import LLMProviderError


class CitationValidator:
    """Ensure final answers cite only verified tool sources."""

    @staticmethod
    def validate(
        structured_output: dict[str, Any],
        tool_invocations: list[ToolInvocation],
    ) -> None:
        required_sources = {
            CitationValidator.normalize_url(url): (url, title)
            for invocation in tool_invocations
            for url, title in CitationValidator.external_sources(invocation)
        }
        citations = structured_output.get("sources", [])
        cited_urls = {
            CitationValidator.normalize_url(citation["url"])
            for citation in citations
            if isinstance(citation, dict) and isinstance(citation.get("url"), str)
        }
        answer = structured_output.get("answer")
        if required_sources and not (required_sources.keys() & cited_urls):
            if isinstance(answer, str):
                answer_urls = {
                    normalized
                    for normalized in required_sources
                    if normalized
                    in {
                        CitationValidator.normalize_url(url)
                        for url in re.findall(r"https?://[^\s<>)\]]+", answer)
                    }
                }
                if answer_urls:
                    source_url, title = required_sources[next(iter(answer_urls))]
                    citations.append({"title": title, "url": source_url})
                    cited_urls.update(answer_urls)
        if required_sources and not (required_sources.keys() & cited_urls):
            raise LLMProviderError(
                "The final response omitted a verified source citation."
            )
        unexpected_urls = cited_urls - required_sources.keys()
        if unexpected_urls:
            raise LLMProviderError(
                "The final response cited URLs not returned by external tools."
            )

    @staticmethod
    def normalize_url(value: str) -> str:
        candidate = value.strip()
        try:
            parts = urlsplit(candidate)
            hostname = parts.hostname
            if not parts.scheme or hostname is None:
                return candidate.rstrip("/")
            host = hostname.lower()
            if host.startswith("www."):
                host = host[4:]
            port = parts.port
            netloc = f"{host}:{port}" if port is not None else host
            path = parts.path.rstrip("/")
            return urlunsplit(
                (parts.scheme.lower(), netloc, path, parts.query, parts.fragment)
            )
        except ValueError:
            return candidate.rstrip("/")

    @staticmethod
    def external_sources(invocation: ToolInvocation) -> list[tuple[str, str]]:
        output = invocation.output_payload
        if not isinstance(output, dict):
            return []
        sources: list[tuple[str, str]] = []
        for veterinarian in output.get("veterinarians", []):
            if isinstance(veterinarian, dict) and isinstance(
                veterinarian.get("maps_url"), str
            ):
                title = veterinarian.get("name")
                sources.append(
                    (
                        veterinarian["maps_url"],
                        title if isinstance(title, str) and title else "Veterinaria",
                    )
                )
        for account in output.get("accounts", []):
            if isinstance(account, dict) and isinstance(
                account.get("profile_url"), str
            ):
                title = account.get("display_name")
                sources.append(
                    (
                        account["profile_url"],
                        title
                        if isinstance(title, str) and title
                        else "Cuenta de adopción",
                    )
                )
        for guideline in output.get("guidelines", []):
            if isinstance(guideline, dict) and isinstance(
                guideline.get("source"), str
            ):
                sources.append((guideline["source"], "Fuente de cuidado"))
        return sources
