from scripts.scale_benchmark import run


def test_scale_benchmark_measures_each_stage_in_an_isolated_runtime():
    result = run(chunks=37, samples=3)
    assert result["chunks"] == 37 and result["documents"] == 5
    assert result["visible_documents"] == 2
    assert result["vector_backend"] == "Qdrant local (in-memory)"
    assert result["samples_per_stage"] == 3
    for stage in (
        "unfiltered_search_ms",
        "filtered_search_ms",
        "sql_allowlist_ms",
        "second_check_ms",
        "full_request_ms",
    ):
        assert 0 < result[stage]["p50"] <= result[stage]["p95"]
    assert result["revoke_to_first_blocked_response_ms"] > 0
