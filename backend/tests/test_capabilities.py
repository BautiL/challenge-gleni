"""Unit tests for the capability registry."""

import unittest

from app.application.services.capabilities import (
    CAPABILITY_REGISTRY,
    resolve_capabilities,
)
from app.domain import Scope


class CapabilityRegistryTests(unittest.TestCase):
    def test_registry_contains_the_three_tools(self) -> None:
        self.assertEqual(
            set(CAPABILITY_REGISTRY),
            {"find_adoption_centers", "list_social_accounts", "query_pet_care"},
        )

    def test_schemas_are_strict_mode_safe(self) -> None:
        for capability in CAPABILITY_REGISTRY.values():
            schema = capability.parameters_schema
            self.assertEqual(schema["type"], "object")
            self.assertFalse(schema["additionalProperties"])
            self.assertEqual(
                set(schema["required"]), set(schema["properties"].keys())
            )
            for property_schema in schema["properties"].values():
                for forbidden in ("minimum", "maximum", "default"):
                    self.assertNotIn(forbidden, property_schema)

    def test_find_centers_schema_never_exposes_coordinates(self) -> None:
        schema = CAPABILITY_REGISTRY["find_adoption_centers"].parameters_schema
        self.assertNotIn("latitude", schema["properties"])
        self.assertNotIn("longitude", schema["properties"])

    def test_query_pet_care_schema_never_exposes_household(self) -> None:
        schema = CAPABILITY_REGISTRY["query_pet_care"].parameters_schema
        self.assertNotIn("household", schema["properties"])

    def test_resolve_capabilities_ignores_unknown_and_duplicates(self) -> None:
        resolved = resolve_capabilities(
            ["find_adoption_centers", "unknown", "find_adoption_centers"]
        )

        self.assertEqual(
            [capability.name for capability in resolved], ["find_adoption_centers"]
        )

    def test_scope_filtering(self) -> None:
        capabilities = resolve_capabilities(
            ["find_adoption_centers", "list_social_accounts"]
        )

        allowed = [
            capability
            for capability in capabilities
            if capability.is_authorized({Scope.FIND_ADOPTION_CENTERS})
        ]

        self.assertEqual(
            [capability.name for capability in allowed], ["find_adoption_centers"]
        )


if __name__ == "__main__":
    unittest.main()
