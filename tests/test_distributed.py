from riskforge.coordinator.k8s_jobs import assignments, indexed_job_manifest


def test_assignments_cover_paths_without_overlap():
    chunks = assignments(250_000, 100_000)
    assert [(c.start, c.count) for c in chunks] == [(0, 100_000), (100_000, 100_000), (200_000, 50_000)]


def test_indexed_job_has_fault_tolerance_settings():
    manifest = indexed_job_manifest("abc123", "riskforge/worker:test", 3)
    assert manifest["spec"]["completionMode"] == "Indexed"
    assert manifest["spec"]["ttlSecondsAfterFinished"] == 300
    assert manifest["spec"]["parallelism"] == 3

