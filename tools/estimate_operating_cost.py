"""Offline cost evidence and explicit monthly scenarios. Never calls a provider.

Usage is read from saved evaluation reports; missing usage stays unknown. This
is a list-price estimate of captured requests, not an account billing statement.
Only identifiers, aggregate usage and timings are emitted, never prompt text,
credentials, provider errors or entire source reports.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PRICES = ROOT / "evaluation/openai-pricing-20261024.json"


def count(value):
    """Accept a measured nonnegative count, preserving the distinction from None."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None


def rounded(value):
    return round(value, 10) if value is not None else None


def llm_cost(usage, price):
    if usage.get("reported") is not True:
        return {"usd": None, "cached_input_known": False, "reason": "usage_not_reported"}
    incoming, outgoing = count(usage.get("input_tokens")), count(usage.get("output_tokens"))
    if incoming is None or outgoing is None:
        return {"usd": None, "cached_input_known": False, "reason": "incomplete_token_counts"}
    cached = count(usage.get("cached_input_tokens"))
    if cached is None:
        cached = count((usage.get("input_token_details") or {}).get("cache_read"))
    cache_known = cached is not None
    if cached is not None and cached > incoming:
        return {"usd": None, "cached_input_known": False, "reason": "invalid_cached_count"}
    cached = cached or 0
    cost = ((incoming - cached) * price["input"] + cached * price["cached_input"] + outgoing * price["output"]) / 1_000_000
    return {"usd": rounded(cost), "cached_input_known": cache_known,
            "reason": "reported_tokens" if cache_known else "cached_split_unknown_all_input_at_standard_rate"}


def unit_cost(units, price):
    return rounded(units * price["input"] / 1_000_000) if count(units) is not None else None


def distribution(values):
    values = sorted(v for v in values if number(v) is not None)
    if not values:
        return {"samples": 0, "mean_ms": None, "p50_ms": None, "p95_ms": None}
    # Nearest-rank p95: stable and explainable for the small demonstration set.
    from math import ceil
    return {"samples": len(values), "mean_ms": round(statistics.mean(values), 2),
            "p50_ms": round(statistics.median(values), 2),
            "p95_ms": round(values[max(0, ceil(len(values) * .95) - 1)], 2)}


def rows_from_report(report, source_kind):
    key = "cases" if source_kind == "voice" else "results"
    for index, case in enumerate(report.get(key, report.get("queries", []))):
        result = case.get("result") or {}
        if not isinstance(result, dict):
            continue
        yield case, result, str(case.get("id", f"{source_kind}-{index + 1}"))


def summarize_reports(paths, prices, defaults):
    rows, source_info, seen, test_overhead = [], [], set(), []
    for source_kind, path in paths:
        raw = path.read_bytes()
        report = json.loads(raw)
        source_info.append({"file": path.name, "sha256": hashlib.sha256(raw).hexdigest(),
                            "kind": source_kind, "tested_at": report.get("tested_at", report.get("created_at")),
                            "registry_sha256": report.get("registry_sha256"),
                            "synthetic_speech": report.get("synthetic_speech") if source_kind == "voice" else None})
        for case, result, case_id in rows_from_report(report, source_kind):
            request_id = result.get("request_id")
            if request_id and request_id in seen:
                continue
            if request_id:
                seen.add(request_id)
            if source_kind == "voice":
                # The harness first makes artificial spoken questions. This is
                # test overhead, not part of a traveler's ordinary voice request.
                input_usage = case.get("input_tts_usage") or {}
                input_model = input_usage.get("tts_model", input_usage.get("model")) or defaults["tts"]
                input_chars = count(input_usage.get("tts_characters", input_usage.get("characters")))
                input_price = prices["models"].get(input_model)
                test_overhead.append({"case": case_id, "model": input_model,
                                      "input_characters": input_chars,
                                      "list_price_usd": unit_cost(input_chars, input_price) if input_price else None})
            metrics = result.get("metrics") or {}
            usage = metrics.get("llm_tokens") or {}
            llm_model = metrics.get("llm_model") or defaults["llm"]
            embedding_model = metrics.get("embedding_model") or defaults["embedding"]
            voice_usage = result.get("tts_usage") or metrics.get("tts_usage") or {}
            tts_model = voice_usage.get("model") or result.get("tts_model") or metrics.get("tts_model") or defaults["tts"]
            llm_price = prices["models"].get(llm_model)
            llm = llm_cost(usage, llm_price) if llm_price else {"usd": None, "cached_input_known": False, "reason": "model_price_unknown"}
            embedding = metrics.get("embedding_tokens")
            if isinstance(embedding, dict):
                embedding = embedding.get("input_tokens", embedding.get("total_tokens"))
            embedding = count(embedding)
            embedding_price = prices["models"].get(embedding_model)
            # Record only successful synthesis. Missing counters in older evidence
            # cannot be recovered from audio size or LLM output-token counts.
            tts_chars = count(voice_usage.get("characters", result.get("tts_characters", metrics.get("tts_characters"))))
            if result.get("tts_error"):
                tts_chars = None
            if source_kind != "voice":
                tts_chars = None
            tts_price = prices["models"].get(tts_model)
            stage_timings = result.get("stage_latency_ms") or metrics.get("stages_ms") or {}
            rows.append({
                "case": case_id, "source_file": path.name, "kind": source_kind,
                "status": result.get("status"), "request_id": request_id,
                "llm_model": llm_model, "llm_model_basis": "reported" if metrics.get("llm_model") else "configured_default_assumption",
                "llm_input_tokens": count(usage.get("input_tokens")) if usage.get("reported") else None,
                "llm_output_tokens": count(usage.get("output_tokens")) if usage.get("reported") else None,
                "llm_list_price_usd": llm["usd"], "llm_price_basis": llm["reason"],
                "embedding_model": embedding_model, "query_embedding_tokens": embedding,
                "query_embedding_list_price_usd": unit_cost(embedding, embedding_price) if embedding_price else None,
                "tts_model": tts_model if source_kind == "voice" else None,
                "tts_input_characters": tts_chars,
                "tts_list_price_usd": unit_cost(tts_chars, tts_price) if source_kind == "voice" and tts_price else None,
                "elapsed_ms": number(result.get("latency_ms", case.get("elapsed_ms"))) if source_kind != "voice" else number(stage_timings.get("total")),
                "stage_ms": {k: number(v) for k, v in stage_timings.items() if number(v) is not None},
            })
    llm_values = [r["llm_list_price_usd"] for r in rows if r["llm_list_price_usd"] is not None]
    embedding_values = [r["query_embedding_list_price_usd"] for r in rows if r["query_embedding_list_price_usd"] is not None]
    voice_rows = [r for r in rows if r["kind"] == "voice"]
    tts_values = [r["tts_list_price_usd"] for r in voice_rows if r["tts_list_price_usd"] is not None]
    return {
        "sources": source_info, "requests": len(rows), "voice_requests": len(voice_rows),
        "captured_llm_input_tokens": sum(r["llm_input_tokens"] or 0 for r in rows),
        "captured_llm_output_tokens": sum(r["llm_output_tokens"] or 0 for r in rows),
        "llm_usage_priced_requests": len(llm_values), "llm_usage_unreported_requests": len(rows) - len(llm_values),
        "query_embedding_priced_requests": len(embedding_values),
        "query_embedding_unreported_requests": len(rows) - len(embedding_values),
        "tts_priced_requests": len(tts_values), "tts_unreported_voice_requests": len(voice_rows) - len(tts_values),
        "captured_llm_list_price_usd": rounded(sum(llm_values)) if llm_values else None,
        "captured_query_embedding_list_price_usd": rounded(sum(embedding_values)) if embedding_values else None,
        "captured_tts_list_price_usd": rounded(sum(tts_values)) if tts_values else None,
        "complete_billed_total_usd": None,
        "synthetic_input_audio_test_overhead": {
            "excluded_from_normal_requests": True, "rows": test_overhead,
            "priced_requests": sum(r["list_price_usd"] is not None for r in test_overhead),
            "captured_list_price_usd": rounded(sum(r["list_price_usd"] for r in test_overhead if r["list_price_usd"] is not None))
                if any(r["list_price_usd"] is not None for r in test_overhead) else None,
        },
        "latency": {kind: distribution(r["elapsed_ms"] for r in rows if r["kind"] == kind) for kind in ("rag", "voice")},
        "rows": rows,
    }


def monthly_scenarios(prices, models, request_counts, *, input_tokens=2000, output_tokens=250,
                      query_embedding_tokens=50, tts_characters=200, voice_share=.3,
                      monthly_server_usd=None, monthly_storage_usd=None,
                      initial_embedding_tokens=None, reindex_embedding_tokens=None, reindexes_per_month=0):
    for amount in (input_tokens, output_tokens, query_embedding_tokens, tts_characters, reindexes_per_month):
        if count(amount) is None:
            raise ValueError("Token/character/request counts must be nonnegative integers")
    if not 0 <= voice_share <= 1:
        raise ValueError("voice_share must be between 0 and 1")
    for amount in (monthly_server_usd, monthly_storage_usd):
        if amount is not None and number(amount) is None:
            raise ValueError("Monthly infrastructure amounts must be nonnegative or omitted")
    for amount in (initial_embedding_tokens, reindex_embedding_tokens):
        if amount is not None and count(amount) is None:
            raise ValueError("Embedding counts must be nonnegative or omitted")
    llm_price, embed_price, tts_price = (prices["models"][models[k]] for k in ("llm", "embedding", "tts"))
    chat = llm_cost({"reported": True, "input_tokens": input_tokens, "output_tokens": output_tokens, "cached_input_tokens": 0}, llm_price)["usd"]
    embed, tts = unit_cost(query_embedding_tokens, embed_price), unit_cost(tts_characters, tts_price)
    per_query = chat + embed + voice_share * tts
    initial = unit_cost(initial_embedding_tokens, embed_price)
    reindex = unit_cost(reindex_embedding_tokens, embed_price)
    monthly_indexing = 0.0 if reindexes_per_month == 0 else (reindex * reindexes_per_month if reindex is not None else None)
    scenarios = []
    for requests in request_counts:
        if count(requests) is None or requests < 1:
            raise ValueError("Monthly requests must be positive integers")
        recurring_parts = [monthly_indexing, monthly_server_usd, monthly_storage_usd]
        total = requests * per_query + sum(recurring_parts) if all(v is not None for v in recurring_parts) else None
        scenarios.append({"monthly_requests": requests, "voice_requests_assumed": requests * voice_share,
                          "query_api_usd": rounded(requests * per_query),
                          "query_api_usd_per_request": rounded(per_query),
                          "monthly_reindex_api_usd": rounded(monthly_indexing),
                          "monthly_server_usd": monthly_server_usd, "monthly_storage_usd": monthly_storage_usd,
                          "monthly_total_usd": rounded(total),
                          "total_usd_per_request": rounded(total / requests) if total is not None else None,
                          "first_month_total_including_initial_embedding_usd": rounded(total + initial) if total is not None and initial is not None else None})
    return {"basis": "Assumptions, not measured demand, a vendor quote, an invoice or a capacity guarantee.",
            "assumptions": {"llm_input_tokens_per_request": input_tokens, "llm_output_tokens_per_request": output_tokens,
                            "query_embedding_tokens_per_request": query_embedding_tokens, "tts_characters_per_voice_request": tts_characters,
                            "voice_share": voice_share, "reindexes_per_month": reindexes_per_month,
                            "initial_embedding_tokens": initial_embedding_tokens, "tokens_per_reindex": reindex_embedding_tokens,
                            "cached_input_tokens": 0, "local_whisper_provider_api_usd": 0,
                            "local_whisper_compute_cost": "not_measured_included_only_if_server_scenario_provided"},
            "initial_ingestion_embedding_api_usd": initial,
            "units": {"llm_usd_per_request": chat, "query_embedding_usd_per_request": embed, "tts_usd_per_voice_request": tts},
            "scenarios": scenarios}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rag", type=Path, action="append", default=[])
    parser.add_argument("--voice", type=Path, action="append", default=[])
    parser.add_argument("--prices", type=Path, default=DEFAULT_PRICES)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--llm-model", default="gpt-4o-mini")
    parser.add_argument("--embedding-model", default="text-embedding-3-small")
    parser.add_argument("--tts-model", default="tts-1")
    parser.add_argument("--monthly-requests", type=int, nargs="+", default=[1000, 10000, 100000])
    parser.add_argument("--input-tokens", type=int, default=2000)
    parser.add_argument("--output-tokens", type=int, default=250)
    parser.add_argument("--query-embedding-tokens", type=int, default=50)
    parser.add_argument("--tts-characters", type=int, default=200)
    parser.add_argument("--voice-share", type=float, default=.3)
    parser.add_argument("--monthly-server-usd", type=float)
    parser.add_argument("--monthly-storage-usd", type=float)
    parser.add_argument("--initial-embedding-tokens", type=int)
    parser.add_argument("--reindex-embedding-tokens", type=int)
    parser.add_argument("--reindexes-per-month", type=int, default=0)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output path; existing evidence is never overwritten")
    prices = json.loads(args.prices.read_text())
    models = {"llm": args.llm_model, "embedding": args.embedding_model, "tts": args.tts_model}
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "prices": prices, "models": models,
              "offline_only": True,
              "limitations": [
                  "Captured usage at public prices is not the shared API account's total usage or remaining balance.",
                  "Missing usage is unknown, never a zero-cost measurement. Unreported retries/failures may still be billed.",
                  "Without cached-input detail, captured LLM inputs use the standard input rate (a conservative pricing assumption).",
                  "Synthetic input-audio generation is test overhead; it is excluded from normal traveler-request scenarios.",
                  "Local Whisper has no hosted STT API charge; local compute, power, administration and storage are unmeasured.",
                  "Latency is backend/client completion time, not time to first token or first audible sound.",
                  "Monthly scenarios assume unchanged workload and unit prices; scaling capacity and tax are not estimated.",
              ]}
    report["captured_requests"] = summarize_reports([("rag", p) for p in args.rag] + [("voice", p) for p in args.voice], prices, models)
    report["planning"] = monthly_scenarios(prices, models, args.monthly_requests,
        input_tokens=args.input_tokens, output_tokens=args.output_tokens,
        query_embedding_tokens=args.query_embedding_tokens, tts_characters=args.tts_characters,
        voice_share=args.voice_share, monthly_server_usd=args.monthly_server_usd,
        monthly_storage_usd=args.monthly_storage_usd, initial_embedding_tokens=args.initial_embedding_tokens,
        reindex_embedding_tokens=args.reindex_embedding_tokens, reindexes_per_month=args.reindexes_per_month)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps({"output": str(args.output), "captured_requests": report["captured_requests"]["requests"],
                      "captured_llm_list_price_usd": report["captured_requests"]["captured_llm_list_price_usd"],
                      "full_account_bill_known": False}, ensure_ascii=False))


if __name__ == "__main__":
    main()
