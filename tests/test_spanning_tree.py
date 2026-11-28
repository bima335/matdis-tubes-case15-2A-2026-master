import pytest
from algorithms.spanning_tree.static_kruskal import StaticKruskal
from algorithms.spanning_tree.subtree_repair import SubtreeRepair
from cases.scenario_loader import ScenarioLoader
from config.settings import DEFAULT_YAML_SCENARIO

# Daftar skenario MST untuk parametrized testing
MST_SCENARIOS = [
    "cases/scenarios/case_09_kebocoran_gas.yaml",
    "cases/scenarios/case_15_pintu_sekat_terkunci.yaml",
    "cases/scenarios/case_18_material_bangunan.yaml",
    "cases/scenarios/case_23_tumpahan_cat.yaml",
    "cases/scenarios/case_24_kabel_putus.yaml",
    "cases/scenarios/case_26_gudang_terbakar.yaml",
    "cases/scenarios/case_28_siskamling_portal.yaml",
]


@pytest.fixture(params=MST_SCENARIOS)
def loaded_mst_scenario(request):
    """Fixture parametrized untuk memuat skenario MST dari YAML."""
    loader = ScenarioLoader(request.param)
    model = loader.build_graph_model()
    plan = loader.get_execution_plan()
    return model, plan, request.param


def test_mst_initial_cost_match(loaded_mst_scenario):
    """Memastikan total cost MST awal dari Basic (Kruskal) == Advance (SubtreeRepair)."""
    model, plan, yaml_path = loaded_mst_scenario

    # Basic
    kruskal = StaticKruskal(model)
    _, cost_basic = kruskal.run()

    # Advance (perlu model baru karena graf bisa termutasi)
    loader = ScenarioLoader(yaml_path)
    model_advance = loader.build_graph_model()
    subtree = SubtreeRepair(model_advance)
    _, cost_advance = subtree.run()

    assert cost_basic == cost_advance, f"Initial cost mismatch on {yaml_path}: {cost_basic} != {cost_advance}"


def test_mst_dynamic_event_cost_match(loaded_mst_scenario):
    """Memastikan total cost MST setelah dynamic event dari Basic == Advance."""
    model, plan, yaml_path = loaded_mst_scenario

    if not plan.get("events"):
        pytest.skip(f"Skenario {yaml_path} tidak memiliki dynamic event.")

    # Basic
    kruskal = StaticKruskal(model)
    kruskal.run()

    # Advance
    loader = ScenarioLoader(yaml_path)
    model_advance = loader.build_graph_model()
    subtree = SubtreeRepair(model_advance)
    subtree.run()

    # Eksekusi semua event secara berurutan
    for event in plan["events"]:
        event_data = {
            "edge": tuple(event["target_edge"]),
            "new_weight": event["new_weight"],
        }
        _, cost_basic = kruskal.handle_dynamic_event(event_data)
        _, cost_advance = subtree.handle_dynamic_event(event_data)

        assert cost_basic == pytest.approx(cost_advance), (
            f"Dynamic cost mismatch on {yaml_path} event {event['target_edge']}: "
            f"{cost_basic} != {cost_advance}"
        )


def test_subtreeRepair_more_efficient_than_kruskal(loaded_mst_scenario):
    """Memastikan Advance menggunakan lebih sedikit step count daripada Basic pada dynamic event."""
    model, plan, yaml_path = loaded_mst_scenario

    if not plan.get("events"):
        pytest.skip(f"Skenario {yaml_path} tidak memiliki dynamic event.")

    # Basic
    kruskal = StaticKruskal(model)
    kruskal.run()
    basic_init_steps = kruskal.step_count

    # Advance
    loader = ScenarioLoader(yaml_path)
    model_advance = loader.build_graph_model()
    subtree = SubtreeRepair(model_advance)
    subtree.run()
    advance_init_steps = subtree.step_count

    # Eksekusi event pertama
    event = plan["events"][0]
    event_data = {
        "edge": tuple(event["target_edge"]),
        "new_weight": event["new_weight"],
    }

    kruskal_before = kruskal.step_count
    subtree_before = subtree.step_count

    kruskal.handle_dynamic_event(event_data)
    subtree.handle_dynamic_event(event_data)

    basic_delta = kruskal.step_count - kruskal_before
    advance_delta = subtree.step_count - subtree_before

    # Advance harus menggunakan step lebih sedikit atau sama untuk dynamic repair
    assert advance_delta <= basic_delta, (
        f"SubtreeRepair tidak lebih efisien pada {yaml_path}: "
        f"Advance steps={advance_delta}, Basic steps={basic_delta}"
    )


def test_subtreeRepair_trace_integrity(loaded_mst_scenario):
    """Memastikan SubtreeRepair mencatat log kuantitatif dengan benar."""
    model, plan, yaml_path = loaded_mst_scenario

    subtree = SubtreeRepair(model)
    subtree.run()

    assert subtree.step_count > 0, "Step count harus > 0 setelah run()"
    assert len(subtree.delta_logs) > 0, "Delta logs tidak boleh kosong"

    # Verifikasi struktur log
    first_log = subtree.delta_logs[0]
    assert "step" in first_log
    assert "event_type" in first_log
    assert "mutations" in first_log
    assert first_log["event_type"] == "INITIALIZATION"