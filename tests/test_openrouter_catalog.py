import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import _bootstrap  # noqa: F401

from scripts.list_openrouter_free import BASE, main


class OpenRouterCatalogTests(unittest.TestCase):
    def test_requires_a_free_variant_and_a_zero_price_structured_endpoint(self):
        candidate = {"supported_parameters": ["structured_outputs", "response_format", "max_tokens"],
                     "pricing": {"prompt": "0.0", "completion": "0"}}
        models = [
            {**candidate, "id": "example/paid"},
            {**candidate, "id": "example/free:free", "reasoning": {"mandatory": True}},
            {**candidate, "id": "example/no-endpoint:free"},
            {**candidate, "id": "example/low-price:free", "pricing": {"prompt": "0", "completion": "0.001"}},
        ]
        compatible = {**candidate, "provider_name": "Eligible"}
        paid = {**compatible, "provider_name": "Paid", "pricing": {"prompt": "0.1", "completion": "0"}}
        output = io.StringIO()
        with (
            patch("scripts.list_openrouter_free.get_data", side_effect=[
                models, {"endpoints": [compatible, paid]}, {"endpoints": [paid]},
            ]) as fetch,
            redirect_stdout(output),
        ):
            code = main([])
        self.assertEqual(code, 0)
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [
            BASE + "?supported_parameters=structured_outputs",
            BASE + "/example/free:free/endpoints",
            BASE + "/example/no-endpoint:free/endpoints",
        ])
        row, = json.loads(output.getvalue())
        self.assertEqual(row["model"], "example/free:free")
        self.assertEqual([endpoint["provider_name"] for endpoint in row["endpoints"]], ["Eligible"])
