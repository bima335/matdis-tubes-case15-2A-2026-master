from algorithms.registry import AlgorithmRegistry
from algorithms.spanning_tree.static_kruskal import StaticKruskal
from core.graph_model import SpatialGraphModel
from typing import Any, Dict, List, Tuple


class SubtreeRepair(StaticKruskal):
    """Algoritma Advance (SOTA) untuk Dynamic MST menggunakan Subtree Repair Strategy.

    Berbeda dengan StaticKruskal yang melakukan recompute dari nol (naive rebuild),
    algoritma ini melakukan 'incremental repair':
    - Jika edge yang berubah TIDAK ada di MST saat ini: evaluasi apakah perlu swap
      (weight turun -> cek cycle, swap dengan edge termahal di cycle).
    - Jika edge yang berubah ADA di MST saat ini: hapus edge tersebut, lalu cari
      edge pengganti minimum untuk menyambungkan dua subtree yang terpisah.
      Hanya edge yang 'crossing' antar dua subtree yang dievaluasi (jauh lebih efisien
      daripada recompute seluruh graf).
    """

    SUPPORTED_EVENT_TYPES = frozenset({"DYNAMIC_EDGE_WEIGHT"})

    def __init__(self, model: SpatialGraphModel):
        super().__init__(model)
        self.mst_edges: List[Tuple[int, int, float]] = []
        self.mst_cost: float = 0.0

    def run(self) -> Tuple[List[Tuple[int, int, float]], float]:
        """Phase 1: Bangun MST awal menggunakan Kruskal (inherit dari parent)."""
        self.mst_edges, self.mst_cost = super().run()
        self._build_mst_adjacency()
        return self.mst_edges, self.mst_cost

    def _build_mst_adjacency(self):
        """Bangun struktur adjacency list dari MST saat ini untuk traversal cepat."""
        self.mst_adj = {node: [] for node in self.graph.nodes()}
        for u, v, w in self.mst_edges:
            self.mst_adj[u].append((v, w))
            self.mst_adj[v].append((u, w))

    def _find_path_in_mst(self, start: int, target: int) -> List[int]:
        """Cari path antara dua node di MST menggunakan BFS (MST adalah pohon, jadi path unik)."""
        if start == target:
            return [start]
        visited = {start}
        queue = [(start, [start])]
        while queue:
            node, path = queue.pop(0)
            for neighbor, _ in self.mst_adj[node]:
                if neighbor == target:
                    return path + [target]
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, path + [neighbor]))
        return []

    def _get_max_edge_on_path(self, path: List[int]) -> Tuple[Tuple[int, int], float]:
        """Cari edge dengan bobot maksimum pada path di MST."""
        max_weight = -1.0
        max_edge = None
        for i in range(len(path) - 1):
            u, v = path[i], path[i + 1]
            # Cari weight edge di MST adjacency
            for neighbor, w in self.mst_adj[u]:
                if neighbor == v:
                    if w > max_weight:
                        max_weight = w
                        max_edge = (u, v)
                    break
        return max_edge, max_weight

    def _remove_edge_from_mst(self, u: int, v: int):
        """Hapus edge dari MST dan update adjacency list."""
        weight = None
        for i, (neighbor, w) in enumerate(self.mst_adj[u]):
            if neighbor == v:
                weight = w
                self.mst_adj[u].pop(i)
                break
        for i, (neighbor, w) in enumerate(self.mst_adj[v]):
            if neighbor == u:
                self.mst_adj[v].pop(i)
                break
        # Hapus dari list mst_edges
        self.mst_edges = [(eu, ev, ew) for eu, ev, ew in self.mst_edges
                          if not ((eu == u and ev == v) or (eu == v and ev == u))]
        if weight is not None:
            self.mst_cost -= weight

    def _add_edge_to_mst(self, u: int, v: int, weight: float):
        """Tambahkan edge baru ke MST dan update adjacency list."""
        self.mst_edges.append((u, v, weight))
        self.mst_adj[u].append((v, weight))
        self.mst_adj[v].append((u, weight))
        self.mst_cost += weight

    def _identify_subtree_nodes(self, root: int) -> set:
        """Identifikasi semua node dalam subtree yang terhubung ke root (setelah edge dihapus)."""
        visited = set()
        stack = [root]
        while stack:
            node = stack.pop()
            if node not in visited:
                visited.add(node)
                for neighbor, _ in self.mst_adj[node]:
                    if neighbor not in visited:
                        stack.append(neighbor)
        return visited

    def _find_min_crossing_edge(self, subtree_a: set, subtree_b: set) -> Tuple[Tuple[int, int], float]:
        """Cari edge dengan bobot minimum yang menghubungkan dua subtree terpisah."""
        min_weight = float("inf")
        min_edge = None
        undirected_graph = self.graph.to_undirected()
        for u, v, data in undirected_graph.edges(data=True):
            weight = float(data.get("weight", 1.0))
            # Cek apakah edge ini crossing antara subtree_a dan subtree_b
            in_a = u in subtree_a and v in subtree_b
            in_b = u in subtree_b and v in subtree_a
            if (in_a or in_b) and weight < min_weight:
                min_weight = weight
                min_edge = (u, v)
        return min_edge, min_weight

    def _edge_in_mst(self, u: int, v: int) -> bool:
        """Cek apakah edge (u, v) ada di MST saat ini."""
        for eu, ev, _ in self.mst_edges:
            if (eu == u and ev == v) or (eu == v and ev == u):
                return True
        return False

    def handle_dynamic_event(self, event_data: Dict[str, Any]) -> Tuple[List[Tuple[int, int, float]], float]:
        """Phase 2: Incremental Repair saat dynamic event (edge weight berubah)."""
        edge = tuple(event_data["edge"])
        new_weight = event_data["new_weight"]
        u, v = edge

        # Catat bobot lama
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
                "strategy": "INCREMENTAL_REPAIR",
                "edge_in_current_mst": self._edge_in_mst(u, v),
            },
        )

        is_in_mst = self._edge_in_mst(u, v)

        if is_in_mst:
            # Edge ada di MST -> hapus dan cari pengganti minimum
            self.log_step(
                event_type="MST_EDGE_AFFECTED",
                state_mutations={
                    "action": "REMOVE_AND_RECONNECT",
                    "removed_edge": [u, v],
                    "old_weight": old_weight,
                },
            )

            # Hapus edge dari MST
            self._remove_edge_from_mst(u, v)

            # Identifikasi dua subtree yang terpisah
            subtree_a = self._identify_subtree_nodes(u)
            subtree_b = self._identify_subtree_nodes(v)

            self.log_step(
                event_type="SUBTREE_IDENTIFIED",
                state_mutations={
                    "subtree_a_size": len(subtree_a),
                    "subtree_b_size": len(subtree_b),
                    "subtree_a_nodes": sorted(subtree_a),
                    "subtree_b_nodes": sorted(subtree_b),
                },
            )

            # Cari edge pengganti minimum yang crossing antar subtree
            replacement_edge, replacement_weight = self._find_min_crossing_edge(subtree_a, subtree_b)

            if replacement_edge is not None:
                ru, rv = replacement_edge
                self._add_edge_to_mst(ru, rv, replacement_weight)

                self.log_step(
                    event_type="REPLACEMENT_EDGE_FOUND",
                    state_mutations={
                        "added_edge": [ru, rv],
                        "weight": replacement_weight,
                        "current_mst_count": len(self.mst_edges),
                        "total_cost": self.mst_cost,
                    },
                )
            else:
                self.log_step(
                    event_type="NO_REPLACEMENT_FOUND",
                    state_mutations={
                        "warning": "Tidak ada edge pengganti yang menghubungkan dua subtree!",
                    },
                )

        else:
            # Edge TIDAK ada di MST -> cek apakah perlu swap (weight turun)
            if new_weight < old_weight:
                # Cari path dari u ke v di MST (akan membentuk cycle jika edge ini ditambahkan)
                path = self._find_path_in_mst(u, v)

                if len(path) > 1:
                    max_edge, max_weight = self._get_max_edge_on_path(path)

                    # Jika edge baru lebih murah dari edge termahal di cycle, lakukan swap
                    if max_edge is not None and new_weight < max_weight:
                        mu, mv = max_edge
                        self._remove_edge_from_mst(mu, mv)
                        self._add_edge_to_mst(u, v, new_weight)

                        self.log_step(
                            event_type="EDGE_SWAP_EXECUTED",
                            state_mutations={
                                "removed_edge": [mu, mv],
                                "removed_weight": max_weight,
                                "added_edge": [u, v],
                                "added_weight": new_weight,
                                "current_mst_count": len(self.mst_edges),
                                "total_cost": self.mst_cost,
                            },
                        )
                    else:
                        self.log_step(
                            event_type="NO_SWAP_NEEDED",
                            state_mutations={
                                "reason": "Edge baru tidak lebih murah dari edge termahal di cycle",
                                "new_weight": new_weight,
                                "max_cycle_weight": max_weight,
                            },
                        )
                else:
                    self.log_step(
                        event_type="NO_SWAP_NEEDED",
                        state_mutations={
                            "reason": "Tidak ada path antara u dan v di MST",
                        },
                    )
            else:
                self.log_step(
                    event_type="NO_SWAP_NEEDED",
                    state_mutations={
                        "reason": "Weight edge naik dan edge tidak di MST, tidak perlu aksi",
                        "new_weight": new_weight,
                        "old_weight": old_weight,
                    },
                )

        return self.mst_edges, self.mst_cost


# Registrasi ke AlgorithmRegistry
AlgorithmRegistry.register("subtree_repair", SubtreeRepair)
AlgorithmRegistry.register_alias("mst_advanced", "subtree_repair")