from riskforge.analysis import analyze
from riskforge.merge import merge_chunks
from riskforge.simulation import default_portfolio, edges_for, simulate_chunk
from riskforge.sizing import choose_mode


def test_simulation_is_reproducible():
    p = default_portfolio()
    edges = edges_for(p.value)
    assert simulate_chunk(p, 0, 1000, 42, edges) == simulate_chunk(p, 0, 1000, 42, edges)


def test_merge_and_split_equivalence():
    p = default_portfolio()
    edges = edges_for(p.value)
    chunks = [simulate_chunk(p, index * 1000, 1000, 42, edges, chunk_index=index) for index in range(4)]
    grouped_a = merge_chunks([chunks[0], chunks[1], chunks[2], chunks[3]])
    grouped_b = merge_chunks([merge_chunks([chunks[0], chunks[2]]), merge_chunks([chunks[1], chunks[3]])])
    assert grouped_a == grouped_b
    assert analyze(grouped_a, edges)["var_95"] == analyze(grouped_b, edges)["var_95"]


def test_sizing_boundaries():
    assert choose_mode(199_999, 200_000, 100_000, 5, 6)["mode"] == "local"
    assert choose_mode(200_000, 200_000, 100_000, 5, 6)["mode"] == "distributed"
    assert choose_mode(1_000_000, 200_000, 100_000, 5, 6)["workers"] == 2


def test_var_is_positive_for_loss_tail():
    p = default_portfolio()
    edges = edges_for(p.value)
    report = analyze(simulate_chunk(p, 0, 5000, 42, edges), edges)
    assert report["var_95"] > 0

