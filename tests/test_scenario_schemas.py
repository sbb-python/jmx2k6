import unittest

from pydantic import ValidationError

from pulsecheck.scenario_schemas import ScenarioRequest


class ScenarioSchemaTests(unittest.TestCase):
    def test_extracts_variables_for_later_steps(self) -> None:
        scenario = ScenarioRequest.model_validate({
            "name": "Customer flow",
            "variables": {"region": "west"},
            "steps": [
                {
                    "endpoint_id": "create",
                    "body": {"region": "{{region}}"},
                    "extract": [
                        {"name": "customer_id", "source": "json", "selector": "$.customer.id"},
                        {"name": "request_id", "source": "header", "selector": "X-Request-ID"},
                    ],
                },
                {
                    "endpoint_id": "read",
                    "path_suffix": "/{{customer_id}}",
                    "headers": {"X-Request-ID": "{{request_id}}"},
                },
            ],
        })
        self.assertEqual(len(scenario.steps), 2)

    def test_rejects_forward_references_and_unsafe_input(self) -> None:
        for step in (
            {"endpoint_id": "one", "path_suffix": "/{{missing}}"},
            {"endpoint_id": "one", "path_suffix": "/../admin"},
            {"endpoint_id": "one", "headers": {"Authorization": "secret"}},
            {"endpoint_id": "one", "headers": {"X-Test": "value\r\nother"}},
            {"endpoint_id": "one", "extract": [{"name": "id", "source": "json", "selector": "$..id"}]},
        ):
            with self.subTest(step=step), self.assertRaises(ValidationError):
                ScenarioRequest.model_validate({"name": "Flow", "steps": [step]})

    def test_csv_data_and_token_references(self) -> None:
        login = {"endpoint_id": "login", "body": {"user": "{{username}}"},
                 "extract": [{"name": "token", "source": "json", "selector": "$.token"}]}
        read = {"endpoint_id": "read", "headers": {"Authorization": "Bearer {{token}}"}}
        ScenarioRequest.model_validate({"name": "Flow", "data_csv": "username\nalice\n", "steps": [login, read]})
        for data_csv, steps in (
            ("", [login]),
            ("username\n", [login]),
            ("username,other\nalice\n", [login]),
            ("username\nalice\n", [read, login]),
        ):
            with self.subTest(data_csv=data_csv), self.assertRaises(ValidationError):
                ScenarioRequest.model_validate({"name": "Flow", "data_csv": data_csv, "steps": steps})

    def test_rejects_duplicate_variable_names(self) -> None:
        with self.assertRaises(ValidationError):
            ScenarioRequest.model_validate({
                "name": "Flow",
                "variables": {"id": "initial"},
                "steps": [{
                    "endpoint_id": "one",
                    "extract": [{"name": "id", "source": "header", "selector": "X-ID"}],
                }],
            })


if __name__ == "__main__":
    unittest.main()
