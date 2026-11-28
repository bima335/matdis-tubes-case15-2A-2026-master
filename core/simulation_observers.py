from pathlib import Path
from typing import Any, Dict, Optional, Set, Tuple

from core.base_algorithm import BaseGraphAlgorithm
from core.simulation_runner import RerouteResult, SimulationObserver, SimulationResult
from core.visualizer import SimpleGraphVisualizer


def _is_mst_edges(items: Any) -> bool:
    return isinstance(items, list) and len(items) > 0 and isinstance(items[0], (tuple, list))


def _edge_key_set(items: Any) -> Set[Tuple[int, int]]:
    keys: Set[Tuple[int, int]] = set()
    if _is_mst_edges(items):
        for edge in items:
            u, v = edge[0], edge[1]
            keys.add((u, v) if u <= v else (v, u))
    return keys


class ConsoleReportObserver(SimulationObserver):

    def __init__(self):
        self._prev_edges: Set[Tuple[int, int]] = set()

    def on_initial_route(self, result: SimulationResult) -> None:
        print(f"=== RUNNING SIMULATION: {result.metadata['title']} ===")
        print(f"Algorithm: {result.algorithm_name}")
        if _is_mst_edges(result.initial_path):
            self._prev_edges = _edge_key_set(result.initial_path)
            print(
                f"-> MST Awal   : {len(result.initial_path)} sisi "
                f"(Total Bobot: {result.initial_cost:.2f} | Steps: {result.initial_steps} | "
                f"Time: {result.initial_elapsed_ms:.3f} ms)"
            )
        else:
            print(f"-> Rute Awal  : {result.initial_path} (Cost: {result.initial_cost})")

    def on_reroute(self, result: SimulationResult, reroute: RerouteResult) -> None:
        desc = " ".join(reroute.description.split())
        print(f"\n[EVENT INJECTED] {desc}")
        if _is_mst_edges(reroute.path):
            curr_edges = _edge_key_set(reroute.path)
            removed = sorted(self._prev_edges - curr_edges)
            added = sorted(curr_edges - self._prev_edges)
            self._prev_edges = curr_edges
            print(
                f"-> MST Baru   : {len(reroute.path)} sisi "
                f"(Total Bobot: {reroute.cost:.2f} | Steps: {reroute.steps} | "
                f"Time: {reroute.elapsed_ms:.3f} ms)"
            )
            if removed or added:
                print(f"   Perubahan  : Lepas {removed} -> Pasang Pengganti {added}")
        else:
            print(f"-> Rute Baru  : {reroute.path} (Cost: {reroute.cost})")

    def on_event_skipped(self, result: SimulationResult, event: Dict[str, Any]) -> None:
        print(
            f"\n[EVENT SKIPPED] {event.get('type')} "
            f"tidak didukung oleh {result.algorithm_name} (butuh algoritma kategori lain)."
        )


class VisualizerSnapshotObserver(SimulationObserver):

    def __init__(
        self,
        graph: Any,
        start_node: Optional[int] = None,
        goal_node: Optional[int] = None,
        save_dir: Optional[Path] = None,
        show: bool = True,
    ):
        self.visualizer = SimpleGraphVisualizer(graph)
        self.start_node = start_node
        self.goal_node = goal_node
        self.save_dir = Path(save_dir) if save_dir is not None else None
        self.show = show
        self._prev_edges: Set[Tuple[int, int]] = set()
        self._event_counter = 0

    def _build_save_path(self, result: SimulationResult, suffix: str) -> Optional[Path]:
        if self.save_dir is None:
            return None
        case_id = result.metadata.get("case_id", "scenario")
        algo = result.algorithm_name.lower()
        return self.save_dir / f"viz_{case_id}_{algo}_{suffix}.png"

    def on_initial_route(self, result: SimulationResult) -> None:
        is_mst = _is_mst_edges(result.initial_path)
        self._prev_edges = _edge_key_set(result.initial_path) if is_mst else set()

        summary = (
            f"MST Awal ({len(result.initial_path)} sisi) | Total Bobot: {result.initial_cost:.2f} | Steps: {result.initial_steps}"
            if is_mst
            else f"Rute Awal: {result.initial_path} (Cost: {result.initial_cost})"
        )
        save_path = self._build_save_path(result, "00_normal")
        saved = self.visualizer.draw_snapshot(
            title=f"[{result.algorithm_name}] Kondisi Normal - {result.metadata['title']}\n{summary}",
            active_path=result.initial_path,
            start_node=self.start_node,
            goal_node=self.goal_node,
            save_path=save_path,
            show=self.show,
        )
        if saved:
            print(f"   [VIZ SAVED] {saved}")

    def on_reroute(self, result: SimulationResult, reroute: RerouteResult) -> None:
        self._event_counter += 1
        is_mst = _is_mst_edges(reroute.path)
        new_edges = []
        if is_mst:
            curr_edges = _edge_key_set(reroute.path)
            new_edges = sorted(curr_edges - self._prev_edges)
            self._prev_edges = curr_edges

        short_desc = " ".join(reroute.description.split())
        if len(short_desc) > 110:
            short_desc = short_desc[:107] + "..."

        summary = (
            f"MST Baru ({len(reroute.path)} sisi) | Total Bobot: {reroute.cost:.2f} | "
            f"Repair Steps: {reroute.steps} | Pengganti: {new_edges}"
            if is_mst
            else f"Rute Baru: {reroute.path} (Cost: {reroute.cost})"
        )
        save_path = self._build_save_path(result, f"{self._event_counter:02d}_event_t{self._event_counter}")
        saved = self.visualizer.draw_snapshot(
            title=f"[{result.algorithm_name}] Event t{self._event_counter}: {short_desc}\n{summary}",
            active_path=reroute.path,
            highlighted_edge=reroute.target_edge,
            new_edges=new_edges,
            start_node=self.start_node,
            goal_node=self.goal_node,
            save_path=save_path,
            show=self.show,
        )
        if saved:
            print(f"   [VIZ SAVED] {saved}")


class TraceExportObserver(SimulationObserver):

    def __init__(self, solver: BaseGraphAlgorithm, include_algorithm_name: bool = False):
        self.solver = solver
        self.include_algorithm_name = include_algorithm_name

    def on_complete(self, result: SimulationResult) -> None:
        case_id = result.metadata["case_id"]
        if self.include_algorithm_name:
            filename = f"output_{case_id}_{result.algorithm_name.lower()}.json"
        else:
            filename = f"output_{case_id}.json"
        saved_path = self.solver.export_trace_json(
            filename,
            metadata={**result.metadata, "algorithm": result.algorithm_name},
        )
        print(f"\n[SUCCESS] Quantitative Trace Log exported to: {saved_path}")
