from algorithms.registry import AlgorithmRegistry
from core.base_algorithm import BaseGraphAlgorithm
from core.graph_model import SpatialGraphModel
from typing import Any, Dict


class StaticKruskal(BaseGraphAlgorithm):
    """Algoritma Dasar Minimum Spanning Tree (Kruskal's Algorithm).

    Pada dynamic event, algoritma ini melakukan recompute dari nol (naive rebuild)
    sebagai baseline pembanding untuk algoritma Advance (Subtree Repair).
    """

    SUPPORTED_EVENT_TYPES = frozenset({"DYNAMIC_EDGE_WEIGHT"})

    def __init__(self, model: SpatialGraphModel):
        super().__init__(model)
        self.parent = {}
        self.rank = {}

    def _find(self, i):
        if self.parent[i] == i:
            return i
        self.parent[i] = self._find(self.parent[i])
        return self.parent[i]

    def _union(self, i, j):
        root_i = self._find(i)
        root_j = self._find(j)
        if root_i != root_j:
            if self.rank[root_i] < self.rank[root_j]:
                self.parent[root_i] = root_j
            elif self.rank[root_i] > self.rank[root_j]:
                self.parent[root_j] = root_i
            else:
                self.parent[root_j] = root_i
                self.rank[root_i] += 1
            return True
        return False

    def _extract_undirected_edges(self):
        """Ekstraksi edge dari graf searah menjadi tak berarah dengan deduplikasi."""
        undirected_graph = self.graph.to_undirected()
        edges = []
        seen = set()
        for u, v, data in undirected_graph.edges(data=True):
            weight = float(data.get("weight", 1.0))
            # Normalisasi pasangan edge agar tidak duplikat (u, v) dan (v, u)
            key = tuple(sorted((u, v)))
            if key not in seen:
                seen.add(key)
            edges.append((weight, u, v))
        return edges

    def run(self) -> tuple[list, float]:
        mst_edges = []
        total_cost = 0.0

        for node in self.graph.nodes():
            self.parent[node] = node
            self.rank[node] = 0

        edges = self._extract_undirected_edges()
        edges.sort(key=lambda x: x[0])

        # LOG: Initialization State
        self.log_step(
            event_type="INITIALIZATION",
            state_mutations={
                "total_edges": len(edges),
                "sorted_edges": [[u, v, w] for w, u, v in edges],
            },
        )

        for weight, u, v in edges:
            if self._find(u) != self._find(v):
                self._union(u, v)
                mst_edges.append((u, v, weight))
                total_cost += weight

                # LOG: Edge Expansion
                self.log_step(
                    event_type="EDGE_ADDED",
                    state_mutations={
                        "added_edge": [u, v],
                        "weight": weight,
                        "current_mst_count": len(mst_edges),
                        "total_cost": total_cost,
                    },
                )

        return mst_edges, total_cost

    def handle_dynamic_event(self, event_data: Dict[str, Any]) -> tuple[list, float]:
        """Baseline: Melakukan recompute MST dari nol setelah perubahan bobot edge."""
        edge = tuple(event_data["edge"])
        new_weight = event_data["new_weight"]
        u, v = edge

        # Catat bobot lama sebelum mutasi
        old_weight = self.graph[u][v].get("weight", 1.0) if self.graph.has_edge(u, v) else None

        # Mutasi bobot edge pada graf asli
        if self.graph.has_edge(u, v):
            self.graph[u][v]["weight"] = new_weight

        # LOG: Dynamic Event Injection
        self.log_step(
            event_type="DYNAMIC_EDGE_WEIGHT",
            state_mutations={
                "target_edge": [u, v],
                "old_weight": old_weight,
                "new_weight": new_weight,
                "strategy": "FULL_RECOMPUTE",
            },
        )

        # Naive rebuild: reset DSU dan jalankan run() dari awal
        self.parent = {}
        self.rank = {}
        return self.run()


# Registrasi ke AlgorithmRegistry
AlgorithmRegistry.register("static_kruskal", StaticKruskal)
AlgorithmRegistry.register_alias("spanning_tree", "static_kruskal")
