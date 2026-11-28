from pathlib import Path
from typing import Any, Iterable, List, Optional, Set, Tuple
import re

import matplotlib.lines as mlines
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import networkx as nx


def _is_edge_list(active_path: Any) -> bool:
    return (
        isinstance(active_path, list)
        and len(active_path) > 0
        and isinstance(active_path[0], (tuple, list))
    )


def _normalize_edge(u: int, v: int) -> Tuple[int, int]:
    return (u, v) if u <= v else (v, u)


def _short_node_label(node: int, raw_label: str, compact: bool) -> str:
    if not raw_label:
        return f"V{node + 1}" if compact else str(node)
    if not compact:
        return f"{node}\n({raw_label})"

    # Format ringkas untuk graf besar (mis. "V15 - LOUNGE (Titik Api)" -> "V15\nLOUNGE")
    match = re.match(r"^(V\d+)\s*-\s*(.+)$", raw_label.strip())
    if match:
        prefix, rest = match.group(1), match.group(2)
        rest = re.sub(r"\s*\([^)]*\)", "", rest).strip()
        rest = rest.replace("Bedroom ", "Bed ")
        rest = rest.replace("Koridor Area ", "Kor A")
        rest = rest.replace("Smoke Stop Door ", "SSD ")
        rest = rest.replace("Pintu Exit Kunci Digital", "Exit Digital")
        rest = rest.replace("Titik Kumpul / Area Aman Luar", "Titik Kumpul")
        rest = rest.replace("Koridor ke Hospital / Admin / Area Merokok Outdoor", "Ke Hospital")
        if len(rest) > 16:
            rest = rest[:15].rstrip() + "…"
        return f"{prefix}\n{rest}"

    short = raw_label[:16].rstrip() + ("…" if len(raw_label) > 16 else "")
    return f"{node}\n{short}"


# Pemetaan risiko vertex persis sesuai denah Floor Plan Auckland Rest Home (V1..V27 -> id 0..26)
CASE15_RISK_BY_ID = {
    0: 1, 1: 1, 2: 1, 3: 1, 5: 1, 6: 1, 8: 1, 9: 1, 10: 1, 11: 1, 12: 1, 25: 1,  # 1 aman
    4: 3, 7: 3, 16: 3, 17: 3, 19: 3, 20: 3, 22: 3, 23: 3,                          # 3 sedang
    13: 4, 15: 4, 18: 4, 21: 4, 24: 4,                                             # 4 tinggi
    14: 5,                                                                         # 5 titik api
    26: 0,                                                                         # titik kumpul
}


def _node_style_for_evacuation(
    node: int, label: str, start_node: Optional[int], goal_node: Optional[int]
) -> Tuple[str, str]:
    """Mengembalikan (fill_color, text_color) persis sesuai peta risiko denah Floor Plan."""
    risk = CASE15_RISK_BY_ID.get(node)
    if risk == 5 or "titik api" in label.lower():
        return "#dc2626", "white"   # Risiko 5: Titik Api (V15)
    if risk == 0 or node == goal_node or "titik kumpul" in label.lower():
        return "#15803d", "white"   # Titik Kumpul (V27)
    if risk == 4:
        return "#fb923c", "#111827"  # Risiko 4: Tinggi (V14, V16, V19, V22, V25)
    if risk == 3:
        return "#fde047", "#111827"  # Risiko 3: Sedang (V5, V8, V17, V18, V20, V21, V23, V24)
    return "#86efac", "#111827"      # Risiko 1: Aman (V1-V4, V6-V7, V9-V13, V26)


class SimpleGraphVisualizer:

    def __init__(self, graph: nx.DiGraph):
        self.graph = graph
        self.pos = nx.get_node_attributes(graph, "pos")
        if not self.pos:
            self.pos = nx.spring_layout(graph, seed=42)

    def draw_snapshot(
        self,
        title: str,
        active_path: Any = None,
        highlighted_edge: Optional[Tuple[int, int]] = None,
        new_edges: Optional[Iterable[Tuple[int, int]]] = None,
        start_node: Optional[int] = None,
        goal_node: Optional[int] = None,
        save_path: Optional[Path] = None,
        show: bool = True,
    ) -> Optional[Path]:
        """Menggambar snapshot graf (mendukung mode Pathfinding maupun MST skala besar)."""
        is_mst = _is_edge_list(active_path)
        large_graph = len(self.graph.nodes) >= 15

        figsize = (16, 10) if large_graph else (9, 5.5)
        fig, ax = plt.subplots(figsize=figsize)
        ax.set_title(title, fontsize=13 if large_graph else 12, fontweight="bold", pad=14)

        # 1. Gambar Node
        node_size = 950 if large_graph else 750
        if large_graph:
            node_colors = []
            text_colors = {}
            for node, data in self.graph.nodes(data=True):
                fill, fg = _node_style_for_evacuation(
                    node, data.get("label", ""), start_node, goal_node
                )
                node_colors.append(fill)
                text_colors[node] = fg
        else:
            node_colors = ["lightblue"] * len(self.graph.nodes)
            text_colors = {node: "#111827" for node in self.graph.nodes}

        nx.draw_networkx_nodes(
            self.graph,
            self.pos,
            ax=ax,
            node_size=node_size,
            node_color=node_colors,
            edgecolors="#1f2937",
            linewidths=1.4,
        )

        # Label node
        font_size_node = 7.2 if large_graph else 8.0
        for node, data in self.graph.nodes(data=True):
            lbl = _short_node_label(node, data.get("label", ""), compact=large_graph)
            x, y = self.pos[node]
            ax.text(
                x,
                y,
                lbl,
                fontsize=font_size_node,
                fontweight="bold",
                color=text_colors[node],
                ha="center",
                va="center",
                zorder=5,
            )

        # 2. Klasifikasi & Gambar Edge
        draw_arrows = not is_mst
        base_graph = self.graph.to_undirected() if is_mst else self.graph

        active_edge_set: Set[Tuple[int, int]] = set()
        if is_mst:
            for item in active_path:
                u, v = item[0], item[1]
                active_edge_set.add(_normalize_edge(u, v))
        elif active_path and len(active_path) > 1:
            for u, v in zip(active_path[:-1], active_path[1:]):
                active_edge_set.add((u, v))

        new_edge_set: Set[Tuple[int, int]] = set()
        if new_edges:
            for item in new_edges:
                u, v = item[0], item[1]
                new_edge_set.add(_normalize_edge(u, v) if is_mst else (u, v))

        hl_key = None
        if highlighted_edge is not None:
            hl_key = (
                _normalize_edge(highlighted_edge[0], highlighted_edge[1])
                if is_mst
                else (highlighted_edge[0], highlighted_edge[1])
            )

        normal_bg_edges = []
        blocked_edges = []
        active_normal_edges = []
        active_new_edges = []

        for u, v, data in base_graph.edges(data=True):
            key = _normalize_edge(u, v) if is_mst else (u, v)
            w = float(data.get("weight", 1.0))
            if key == hl_key:
                continue
            if w >= 900.0:
                blocked_edges.append((u, v))
            elif key in new_edge_set:
                active_new_edges.append((u, v))
            elif key in active_edge_set:
                active_normal_edges.append((u, v))
            else:
                normal_bg_edges.append((u, v))

        def _draw_edges(edgelist, edge_color, width, style="solid", alpha=1.0, arrowsize=16):
            kwargs = {
                "ax": ax,
                "edgelist": edgelist,
                "edge_color": edge_color,
                "width": width,
                "style": style,
                "alpha": alpha,
                "arrows": draw_arrows,
            }
            if draw_arrows:
                kwargs["arrowsize"] = arrowsize
            nx.draw_networkx_edges(base_graph, self.pos, **kwargs)

        # Background edges (non-aktif)
        if normal_bg_edges:
            _draw_edges(
                normal_bg_edges,
                edge_color="#94a3b8",
                width=1.4,
                style="dashed" if is_mst else "solid",
                alpha=0.7,
                arrowsize=14,
            )

        # Blocked / untenable edges (weight >= 900)
        if blocked_edges:
            _draw_edges(
                blocked_edges,
                edge_color="#991b1b",
                width=2.6,
                style="dotted",
                alpha=0.9,
                arrowsize=16,
            )

        # Active MST / Path edges
        if active_normal_edges:
            _draw_edges(
                active_normal_edges,
                edge_color="#16a34a",
                width=3.6 if large_graph else 4.0,
                arrowsize=18,
            )

        # Newly added replacement edges (pasca-event)
        if active_new_edges:
            _draw_edges(
                active_new_edges,
                edge_color="#2563eb",
                width=4.4,
                arrowsize=20,
            )

        # Highlighted dynamic event edge
        if highlighted_edge is not None:
            _draw_edges(
                [highlighted_edge],
                edge_color="#dc2626",
                width=3.8,
                style="dashed",
                arrowsize=20,
            )

        # Label bobot edge
        edge_labels = {}
        for u, v, data in base_graph.edges(data=True):
            w = float(data.get("weight", 1.0))
            edge_labels[(u, v)] = "∞(999)" if w >= 900.0 else f"{w:.1f}"

        nx.draw_networkx_edge_labels(
            base_graph,
            self.pos,
            ax=ax,
            edge_labels=edge_labels,
            font_size=7.0 if large_graph else 8.5,
            bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.78},
        )

        # 3. Legenda (sangat membantu saat presentasi video)
        legend_handles = [
            mlines.Line2D([], [], color="#16a34a", linewidth=3.5, label="Sisi MST Aktif" if is_mst else "Rute Aktif"),
            mlines.Line2D([], [], color="#94a3b8", linewidth=1.5, linestyle="--" if is_mst else "-", label="Koridor Cadangan (Non-MST)" if is_mst else "Jalur Lain"),
        ]
        if active_new_edges:
            legend_handles.append(
                mlines.Line2D([], [], color="#2563eb", linewidth=4.0, label="Sisi Pengganti Baru (Repair)")
            )
        if highlighted_edge is not None:
            legend_handles.append(
                mlines.Line2D([], [], color="#dc2626", linewidth=3.5, linestyle="--", label="Sisi Terdampak Event Dinamis")
            )
        if large_graph:
            legend_handles.extend([
                mpatches.Patch(facecolor="#86efac", edgecolor="#1f2937", label="Risiko 1: Aman"),
                mpatches.Patch(facecolor="#fde047", edgecolor="#1f2937", label="Risiko 3: Sedang"),
                mpatches.Patch(facecolor="#fb923c", edgecolor="#1f2937", label="Risiko 4: Tinggi"),
                mpatches.Patch(facecolor="#dc2626", edgecolor="#1f2937", label="Risiko 5: Titik Api (V15)"),
                mpatches.Patch(facecolor="#15803d", edgecolor="#1f2937", label="Titik Kumpul (V27)"),
            ])

        ax.legend(
            handles=legend_handles,
            loc="upper left",
            fontsize=8.0 if large_graph else 8.5,
            framealpha=0.92,
            ncol=2 if large_graph else 1,
        )

        ax.axis("off")
        fig.tight_layout()

        saved: Optional[Path] = None
        if save_path is not None:
            save_path = Path(save_path)
            save_path.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(save_path, dpi=180, bbox_inches="tight")
            saved = save_path

        if show:
            plt.show()
        else:
            plt.close(fig)

        return saved
