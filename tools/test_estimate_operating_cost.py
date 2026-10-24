import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("cost", Path(__file__).with_name("estimate_operating_cost.py"))
COST = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COST)
PRICES = json.loads(COST.DEFAULT_PRICES.read_text())
MODELS = {"llm": "gpt-4o-mini", "embedding": "text-embedding-3-small", "tts": "tts-1"}


class OperatingCostTests(unittest.TestCase):
    def test_standard_and_cached_token_units(self):
        measured = {"reported": True, "input_tokens": 1_000_000, "output_tokens": 1_000_000, "cached_input_tokens": 500_000}
        self.assertAlmostEqual(COST.llm_cost(measured, PRICES["models"][MODELS["llm"]])["usd"], .7125)

    def test_unknown_is_not_zero(self):
        self.assertIsNone(COST.llm_cost({"input_tokens": 0, "output_tokens": 0, "reported": False}, PRICES["models"][MODELS["llm"]])["usd"])
        self.assertIsNone(COST.unit_cost(None, PRICES["models"][MODELS["embedding"]]))
        self.assertEqual(COST.unit_cost(0, PRICES["models"][MODELS["embedding"]]), 0)
        self.assertIsNone(COST.count(True))

    def test_tts_is_characters_not_llm_tokens(self):
        self.assertAlmostEqual(COST.unit_cost(200, PRICES["models"][MODELS["tts"]]), .003)
        self.assertAlmostEqual(COST.unit_cost(200, PRICES["models"][MODELS["embedding"]]), .000004)

    def test_scenarios_separate_initial_and_ongoing_cost(self):
        report = COST.monthly_scenarios(PRICES, MODELS, [1000], monthly_server_usd=20, monthly_storage_usd=2,
            initial_embedding_tokens=1_000_000, reindex_embedding_tokens=1_000_000, reindexes_per_month=2)
        row = report["scenarios"][0]
        self.assertAlmostEqual(row["query_api_usd"], 1.351)
        self.assertAlmostEqual(row["monthly_total_usd"], 23.391)
        self.assertAlmostEqual(row["first_month_total_including_initial_embedding_usd"], 23.411)

    def test_unquoted_server_leaves_total_unknown(self):
        row = COST.monthly_scenarios(PRICES, MODELS, [1000])["scenarios"][0]
        self.assertIsNone(row["monthly_server_usd"])
        self.assertIsNone(row["monthly_total_usd"])
        self.assertAlmostEqual(row["query_api_usd"], 1.351)

    def test_report_deduplicates_requests_and_does_not_copy_prompts(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.json"
            row = {"id": "synthetic", "question": "MUST NOT APPEAR", "result": {"request_id": "request-a", "status": "ok", "metrics": {"llm_tokens": {"reported": True, "input_tokens": 2000, "output_tokens": 250}, "embedding_tokens": None}}}
            path.write_text(json.dumps({"results": [row, row]}))
            report = COST.summarize_reports([("rag", path)], PRICES, MODELS)
            self.assertEqual(report["requests"], 1)
            self.assertNotIn("MUST NOT APPEAR", json.dumps(report))
            self.assertIsNone(report["captured_query_embedding_list_price_usd"])
            self.assertAlmostEqual(report["captured_llm_list_price_usd"], .00045)

    def test_invalid_scenario_is_rejected(self):
        with self.assertRaises(ValueError):
            COST.monthly_scenarios(PRICES, MODELS, [1000], voice_share=1.1)
        with self.assertRaises(ValueError):
            COST.monthly_scenarios(PRICES, MODELS, [1000], initial_embedding_tokens=-1)

    def test_synthetic_input_tts_is_separate_test_overhead(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "voice.json"
            row = {"input_tts_usage": {"tts_model": "tts-1", "tts_characters": 100},
                   "result": {"tts_model": "tts-1", "tts_characters": 200, "metrics": {}}}
            path.write_text(json.dumps({"cases": [row], "synthetic_speech": True}))
            report = COST.summarize_reports([("voice", path)], PRICES, MODELS)
            self.assertAlmostEqual(report["captured_tts_list_price_usd"], .003)
            self.assertAlmostEqual(report["synthetic_input_audio_test_overhead"]["captured_list_price_usd"], .0015)


if __name__ == "__main__":
    unittest.main()
