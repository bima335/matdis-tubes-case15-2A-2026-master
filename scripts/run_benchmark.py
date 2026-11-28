import argparse
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib.pyplot as plt
import pandas as pd

from algorithms.registry import AlgorithmRegistry, resolve_algorithm_key
from cases.scenario_loader import ScenarioLoader
from config.settings import DEFAULT_ALGORITHM, OUTPUT_DIR
from core.simulation_runner import SimulationResult, SimulationRunner
from scripts.cli_utils import collect_scenario_paths


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scripts.run_benchmark",
        description="Benchmark runtime, step count, & cost (mendukung komparasi side-by-side Basic vs Advance).",
    )
    parser.add_argument(
        "scenarios",
        nargs="*",
        help="Path file YAML dan/atau folder skenario. Kosongkan untuk memakai default/batch.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Benchmark seluruh skenario di folder cases/scenarios.",
    )
    parser.add_argument(
        "-a",
        "--algorithm",
        default=None,
        help="Registry key/alias algoritma tunggal (mis. static_kruskal, subtree_repair).",
    )
    parser.add_argument(
        "--algorithms",
        nargs="+",
        default=None,
        help="Bandingkan beberapa algoritma berdampingan (mis. --algorithms static_kruskal subtree_repair).",
    )
    parser.add_argument(
        "-r",
        "--repeats",
        type=int,
        default=1,
        help="Jumlah pengulangan eksekusi per algoritma untuk merata-ratakan runtime (default: 1).",
    )
    parser.add_argument(
        "--export",
        action="store_true",
        help="Ekspor hasil benchmark ke CSV, Excel (.xlsx), dan grafik perbandingan PNG di folder output/.",
    )
    return parser


def run_single(
    yaml_path: Path, algorithm_override: Optional[str] = None
):
    loader = ScenarioLoader(yaml_path)
    metadata = loader.get_metadata()
    plan = loader.get_execution_plan()
    graph_model = loader.build_graph_model()

    algorithm_key = resolve_algorithm_key(
        algorithm_override, plan, metadata, DEFAULT_ALGORITHM
    )
    solver = AlgorithmRegistry.create(algorithm_key, graph_model)

    result = SimulationRunner(solver=solver, plan=plan, metadata=metadata).execute()
    return algorithm_key, solver, result


def benchmark_scenario_algorithm(
    yaml_path: Path,
    algorithm_override: Optional[str] = None,
    repeats: int = 1,
) -> Dict[str, Any]:
    runs = max(1, repeats)
    init_ms_total = 0.0
    reroute_ms_total = 0.0
    last_solver = None
    last_result: Optional[SimulationResult] = None

    for _ in range(runs):
        _, solver, result = run_single(yaml_path, algorithm_override=algorithm_override)
        init_ms_total += result.initial_elapsed_ms
        reroute_ms_total += sum(r.elapsed_ms for r in result.reroutes)
        last_solver = solver
        last_result = result

    assert last_result is not None and last_solver is not None
    final_cost = (
        last_result.reroutes[-1].cost if last_result.reroutes else last_result.initial_cost
    )
    repair_steps = sum(r.steps for r in last_result.reroutes)
    avg_init_ms = init_ms_total / runs
    avg_reroute_ms = reroute_ms_total / runs

    return {
        "case": last_result.metadata.get("case_id", yaml_path.stem),
        "algorithm": last_result.algorithm_name,
        "init_cost": round(float(last_result.initial_cost), 2),
        "final_cost": round(float(final_cost), 2),
        "init_steps": last_result.initial_steps,
        "repair_steps": repair_steps,
        "steps": last_solver.step_count,
        "initial_ms": avg_init_ms,
        "reroute_ms": avg_reroute_ms,
        "total_ms": avg_init_ms + avg_reroute_ms,
        "events_count": len(last_result.reroutes),
        "repeats": runs,
    }


def _print_comparison_summary(rows: List[Dict[str, Any]]) -> None:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row["case"], []).append(row)

    for case_id, items in grouped.items():
        if len(items) < 2:
            continue
        base, adv = items[0], items[1]
        opt_match = math.isclose(base["final_cost"], adv["final_cost"], rel_tol=1e-6, abs_tol=1e-6)
        step_saved_pct = (
            ((base["repair_steps"] - adv["repair_steps"]) / base["repair_steps"]) * 100.0
            if base["repair_steps"] > 0
            else 0.0
        )
        time_saved_pct = (
            ((base["reroute_ms"] - adv["reroute_ms"]) / base["reroute_ms"]) * 100.0
            if base["reroute_ms"] > 0
            else 0.0
        )
        print(f"\n=== SIDE-BY-SIDE SUMMARY: {case_id} ({base['algorithm']} vs {adv['algorithm']}) ===")
        print(
            f"  - Global Optimum Match : {'YA' if opt_match else 'TIDAK'} "
            f"(Init: {base['init_cost']:.2f} vs {adv['init_cost']:.2f} | "
            f"Final: {base['final_cost']:.2f} vs {adv['final_cost']:.2f})"
        )
        print(
            f"  - Dynamic Repair Steps : {base['repair_steps']} -> {adv['repair_steps']} "
            f"({step_saved_pct:+.1f}% penghematan step pasca-event)"
        )
        print(
            f"  - Dynamic Repair Time  : {base['reroute_ms']:.4f} ms -> {adv['reroute_ms']:.4f} ms "
            f"({time_saved_pct:+.1f}% perubahan waktu perbaikan)"
        )
        print(
            f"  - Total Runtime        : {base['total_ms']:.4f} ms -> {adv['total_ms']:.4f} ms "
            f"(rata-rata {base['repeats']}x run)"
        )


def _export_results(rows: List[Dict[str, Any]]) -> None:
    df = pd.DataFrame(rows)
    case_tag = rows[0]["case"] if len({r["case"] for r in rows}) == 1 else "multi_scenario"

    csv_path = OUTPUT_DIR / f"benchmark_{case_tag}.csv"
    xlsx_path = OUTPUT_DIR / f"benchmark_{case_tag}.xlsx"
    chart_path = OUTPUT_DIR / f"benchmark_{case_tag}_comparison.png"

    df.to_csv(csv_path, index=False)
    df.to_excel(xlsx_path, index=False)

    # Buat grafik perbandingan 2 panel jika ada >= 2 baris untuk 1 kasus
    if len(rows) >= 2 and len({r["case"] for r in rows}) == 1:
        algos = [r["algorithm"] for r in rows]
        init_steps = [r["init_steps"] for r in rows]
        repair_steps = [r["repair_steps"] for r in rows]
        init_ms = [r["initial_ms"] for r in rows]
        repair_ms = [r["reroute_ms"] for r in rows]

        x = list(range(len(algos)))
        width = 0.34

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))
        fig.suptitle(
            f"Komparasi Performa Basic vs Advance — {case_tag} (avg {rows[0]['repeats']}x run)",
            fontsize=13,
            fontweight="bold",
        )

        # Panel 1: Step Count (Init vs Dynamic Repair)
        b1 = ax1.bar([i - width / 2 for i in x], init_steps, width, label="Fase Awal (Init)", color="#64748b")
        b2 = ax1.bar([i + width / 2 for i in x], repair_steps, width, label="Fase Dinamis (t1 + t2)", color="#2563eb")
        ax1.set_title("Jumlah Step / Operasi Log", fontweight="bold")
        ax1.set_ylabel("Jumlah Step")
        ax1.set_xticks(x)
        ax1.set_xticklabels(algos, fontweight="bold")
        ax1.legend()
        ax1.grid(axis="y", linestyle="--", alpha=0.4)
        for bar in list(b1) + list(b2):
            h = bar.get_height()
            ax1.annotate(f"{int(h)}", (bar.get_x() + bar.get_width() / 2, h),
                         ha="center", va="bottom", fontsize=9, fontweight="bold")

        # Panel 2: Runtime (ms) (Init vs Dynamic Repair)
        b3 = ax2.bar([i - width / 2 for i in x], init_ms, width, label="Fase Awal (Init)", color="#64748b")
        b4 = ax2.bar([i + width / 2 for i in x], repair_ms, width, label="Fase Dinamis (t1 + t2)", color="#16a34a")
        ax2.set_title("Waktu Komputasi Rata-rata (ms)", fontweight="bold")
        ax2.set_ylabel("Waktu (ms)")
        ax2.set_xticks(x)
        ax2.set_xticklabels(algos, fontweight="bold")
        ax2.legend()
        ax2.grid(axis="y", linestyle="--", alpha=0.4)
        for bar in list(b3) + list(b4):
            h = bar.get_height()
            ax2.annotate(f"{h:.4f}", (bar.get_x() + bar.get_width() / 2, h),
                         ha="center", va="bottom", fontsize=9, fontweight="bold")

        fig.tight_layout()
        fig.savefig(chart_path, dpi=180, bbox_inches="tight")
        plt.close(fig)
        print(f"  [CHART SAVED] {chart_path}")

    print(f"  [CSV SAVED]   {csv_path}")
    print(f"  [XLSX SAVED]  {xlsx_path}")


def main(argv: Optional[List[str]] = None) -> None:
    args = build_parser().parse_args(argv)
    scenario_paths = collect_scenario_paths(args.scenarios, include_all=args.all)

    algo_list: List[Optional[str]] = (
        args.algorithms if args.algorithms else [args.algorithm]
    )

    rows = []
    for yaml_path in scenario_paths:
        for algo_key in algo_list:
            rows.append(
                benchmark_scenario_algorithm(
                    yaml_path, algorithm_override=algo_key, repeats=args.repeats
                )
            )

    print("\n----------------------------------------- BENCHMARK RESULTS -----------------------------------------")
    print(
        f" {'Case':<28} {'Algorithm':<15} {'InitCost':>9} {'FinCost':>9} "
        f"{'InitStp':>7} {'RepStp':>7} {'TotStp':>7} {'Init(ms)':>10} {'Rep(ms)':>10}"
    )
    print(" " + "-" * 108)
    for row in rows:
        print(
            f" {row['case']:<28} {row['algorithm']:<15} {row['init_cost']:>9.2f} {row['final_cost']:>9.2f} "
            f"{row['init_steps']:>7} {row['repair_steps']:>7} {row['steps']:>7} "
            f"{row['initial_ms']:>10.4f} {row['reroute_ms']:>10.4f}"
        )
    print(" " + "-" * 108)
    print(f" Total runs: {len(rows)} (avg {max(1, args.repeats)}x repeats per row)")
    print("-----------------------------------------------------------------------------------------------------")

    _print_comparison_summary(rows)

    if args.export:
        print("\n=== EXPORTING BENCHMARK ARTIFACTS ===")
        _export_results(rows)


if __name__ == "__main__":
    main(sys.argv[1:])
