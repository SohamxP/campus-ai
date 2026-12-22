from evaluation.phase7.quality import CASES, GOOD, BAD, evaluate, score
from evaluation.phase7.load import summarize, percentile

def test_rubric_controls():
    assert all(r["passed"] for r in evaluate(GOOD).values())
    assert not any(r["passed"] for r in evaluate(BAD).values())
    assert not score(CASES[0],"FIFO queue [Source 9]")["passed"]

def test_latency_statistics_separate_rejections():
    report=summarize([{"status":200,"ms":100},{"status":200,"ms":200},
                      {"status":429,"ms":1},{"status":503,"ms":2}],1)
    assert report["success_p50_ms"]==150
    assert report["success_p95_ms"]==200
    assert report["rejected_p95_ms"]==1
    assert report["unexpected"]==1
    assert report["throughput_success_per_s"]==2
    assert percentile([],.99) is None
