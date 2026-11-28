(function () {
  const SVG_NS = "http://www.w3.org/2000/svg";
  const VIEW_W = 1100;
  const VIEW_H = 660;
  const PAD_X = 72;
  const PAD_Y = 58;

  const state = {
    activeAlgo: "subtree_repair",
    trace: null,
    frames: [],
    phaseEndFrame: { 0: 0, 1: 0, 2: 0 },
    currentFrameIdx: 0,
    timerId: null,
    nodesById: {},
    nodeCoords: {},
  };

  // DOM References
  const svg = document.getElementById("graphSvg");
  const tooltip = document.getElementById("hoverTooltip");
  const phaseBadge = document.getElementById("phaseBadge");
  const canvasTitle = document.getElementById("canvasTitle");
  const stepPill = document.getElementById("stepPill");
  const eventTypePill = document.getElementById("eventTypePill");
  const kpiCost = document.getElementById("kpiCost");
  const kpiEdges = document.getElementById("kpiEdges");
  const kpiSteps = document.getElementById("kpiSteps");
  const kpiStrategy = document.getElementById("kpiStrategy");
  const stepNarrative = document.getElementById("stepNarrative");
  const stepSlider = document.getElementById("stepSlider");
  const sliderMaxLabel = document.getElementById("sliderMaxLabel");
  const btnPlay = document.getElementById("btnPlay");
  const speedSelect = document.getElementById("speedSelect");

  function edgeKey(u, v) {
    return u <= v ? `${u}-${v}` : `${v}-${u}`;
  }

  function shortLabel(node) {
    const raw = (node.label || "").trim();
    const m = raw.match(/^(V\d+)\s*-\s*(.+)$/);
    if (m) {
      let rest = m[2].replace(/\s*\([^)]*\)/g, "").trim();
      rest = rest
        .replace("Bedroom ", "Bed ")
        .replace("Koridor Area ", "Kor A")
        .replace("Smoke Stop Door ", "SSD ")
        .replace("Pintu Exit Kunci Digital", "Exit Digital")
        .replace("Titik Kumpul / Area Aman Luar", "Titik Kumpul")
        .replace("Koridor ke Hospital / Admin / Area Merokok Outdoor", "Ke Hospital");
      if (rest.length > 14) rest = rest.slice(0, 13).trim() + "…";
      return [m[1], rest];
    }
    return [`V${node.id + 1}`, raw.slice(0, 12)];
  }

  function nodeTag(id) {
    const n = state.nodesById[id];
    if (!n) return `Node ${id}`;
    const m = (n.label || "").match(/^(V\d+)/);
    return m ? `${m[1]} (id:${id})` : `Node ${id}`;
  }

  // Pemetaan risiko vertex persis sesuai denah Floor Plan Auckland Rest Home (V1..V27 -> id 0..26)
  const CASE15_RISK_BY_ID = {
    0: 1, 1: 1, 2: 1, 3: 1, 5: 1, 6: 1, 8: 1, 9: 1, 10: 1, 11: 1, 12: 1, 25: 1, // 1 aman
    4: 3, 7: 3, 16: 3, 17: 3, 19: 3, 20: 3, 22: 3, 23: 3,                         // 3 sedang
    13: 4, 15: 4, 18: 4, 21: 4, 24: 4,                                            // 4 tinggi
    14: 5,                                                                        // 5 titik api
    26: 0,                                                                        // titik kumpul
  };

  function nodeStyle(node) {
    const risk = CASE15_RISK_BY_ID[node.id];
    const low = (node.label || "").toLowerCase();
    if (risk === 5 || low.includes("titik api")) return { fill: "#dc2626", text: "#ffffff", riskText: "Risiko 5 (Titik Api)" };
    if (risk === 0 || low.includes("titik kumpul")) return { fill: "#15803d", text: "#ffffff", riskText: "Titik Kumpul (Goal)" };
    if (risk === 4) return { fill: "#fb923c", text: "#0f172a", riskText: "Risiko 4 (Tinggi)" };
    if (risk === 3) return { fill: "#fde047", text: "#0f172a", riskText: "Risiko 3 (Sedang)" };
    return { fill: "#86efac", text: "#0f172a", riskText: "Risiko 1 (Aman)" };
  }

  function computeLayout(nodes) {
    const xs = nodes.map((n) => n.pos[0]);
    const ys = nodes.map((n) => n.pos[1]);
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);
    const spanX = Math.max(maxX - minX, 1);
    const spanY = Math.max(maxY - minY, 1);

    const coords = {};
    nodes.forEach((n) => {
      const nx = PAD_X + ((n.pos[0] - minX) / spanX) * (VIEW_W - 2 * PAD_X);
      // Invert Y agar koordinat Cartesian YAML (y naik ke atas) tampil sesuai denah
      const ny = VIEW_H - PAD_Y - ((n.pos[1] - minY) / spanY) * (VIEW_H - 2 * PAD_Y);
      coords[n.id] = { x: nx, y: ny };
    });
    return coords;
  }

  function buildFrames(trace) {
    const topo = trace.initial_topology;
    const baseWeights = {};
    topo.edges.forEach((e) => {
      baseWeights[edgeKey(e.from, e.to)] = Number(e.weight);
    });

    const frames = [];
    let currentWeights = { ...baseWeights };
    let currentMst = new Set();
    let currentCost = 0.0;
    let currentPhase = 0;
    let currentStrategy = "MST_INIT";
    let affectedEdge = null;
    let dynamicEventCount = 0;

    // Frame 0: Kondisi awal sebelum langkah pertama
    frames.push({
      step: 0,
      phase: 0,
      eventType: "READY",
      strategy: "MST_INIT",
      edgeWeights: { ...currentWeights },
      mstEdges: new Set(currentMst),
      newEdge: null,
      affectedEdge: null,
      subtreeA: null,
      subtreeB: null,
      totalCost: 0.0,
      narrative:
        "Graf awal siap dijalankan (27 vertex, 31 edge). Tekan Play, Next, atau tombol Lompat Fase untuk melihat pembentukan MST dan respons gangguan dinamis.",
    });

    const phaseEnd = { 0: 0, 1: 0, 2: 0 };

    (trace.raw_quantitative_trace || []).forEach((entry) => {
      const ev = entry.event_type;
      const m = entry.mutations || {};
      let newEdge = null;
      let subtreeA = null;
      let subtreeB = null;
      let narrative = "";

      if (ev === "INITIALIZATION") {
        currentMst = new Set();
        currentCost = 0.0;
        if (currentPhase === 0) {
          narrative = `Inisialisasi Kruskal: mengurutkan ${m.total_edges} sisi dari bobot risiko terkecil ke terbesar.`;
        } else {
          narrative = `[FULL RECOMPUTE] StaticKruskal mereset seluruh pohon MST dan mengurutkan ulang ${m.total_edges} sisi dari nol pasca-gangguan t${currentPhase}.`;
        }
      } else if (ev === "EDGE_ADDED") {
        const [u, v] = m.added_edge;
        const k = edgeKey(u, v);
        currentMst.add(k);
        currentCost = Number(m.total_cost);
        newEdge = k;
        narrative = `Menambahkan sisi aman ${nodeTag(u)} ↔ ${nodeTag(v)} (bobot ${Number(m.weight).toFixed(2)}). Total sisi MST: ${m.current_mst_count}, total bobot: ${currentCost.toFixed(2)}.`;
      } else if (ev === "DYNAMIC_EDGE_WEIGHT") {
        dynamicEventCount += 1;
        currentPhase = Math.min(dynamicEventCount, 2);
        const [u, v] = m.target_edge;
        const k = edgeKey(u, v);
        currentWeights[k] = Number(m.new_weight);
        affectedEdge = k;
        currentStrategy = m.strategy || currentStrategy;
        const statusStr = Number(m.new_weight) >= 900 ? "BLOKADE TOTAL (999.0 / Untenable)" : `naik ke ${Number(m.new_weight).toFixed(2)}`;
        narrative = `[EVENT t${currentPhase}] Gangguan dinamis pada sisi ${nodeTag(u)} ↔ ${nodeTag(v)}: bobot berubah dari ${Number(m.old_weight).toFixed(2)} menjadi ${statusStr}. Strategi: ${currentStrategy}.`;
      } else if (ev === "MST_EDGE_AFFECTED") {
        const [u, v] = m.removed_edge;
        const k = edgeKey(u, v);
        currentMst.delete(k);
        currentCost = Math.max(0, currentCost - Number(m.old_weight || 0));
        narrative = `[INCREMENTAL REPAIR] Sisi terdampak ${nodeTag(u)} ↔ ${nodeTag(v)} termasuk bagian MST aktif, sehingga dilepas dari pohon untuk memicu pencarian sisi pengganti.`;
      } else if (ev === "SUBTREE_IDENTIFIED") {
        subtreeA = new Set(m.subtree_a_nodes || []);
        subtreeB = new Set(m.subtree_b_nodes || []);
        narrative = `Pohon terbelah menjadi 2 komponen: Subtree A (${m.subtree_a_size} vertex, halo biru) dan Subtree B (${m.subtree_b_size} vertex, halo ungu). Algoritma hanya mengevaluasi sisi penghubung (crossing edges) antar kedua subtree.`;
      } else if (ev === "REPLACEMENT_EDGE_FOUND") {
        const [u, v] = m.added_edge;
        const k = edgeKey(u, v);
        currentMst.add(k);
        currentCost = Number(m.total_cost);
        newEdge = k;
        narrative = `Sisi pengganti minimum ditemukan! Memasang ${nodeTag(u)} ↔ ${nodeTag(v)} (bobot ${Number(m.weight).toFixed(2)}) untuk menyatukan kembali kedua subtree. Total bobot MST baru: ${currentCost.toFixed(2)}.`;
      } else {
        narrative = `${ev}: ${JSON.stringify(m)}`;
      }

      frames.push({
        step: entry.step,
        phase: currentPhase,
        eventType: ev,
        strategy: currentStrategy,
        edgeWeights: { ...currentWeights },
        mstEdges: new Set(currentMst),
        newEdge,
        affectedEdge,
        subtreeA,
        subtreeB,
        totalCost: currentCost,
        narrative,
      });

      phaseEnd[currentPhase] = frames.length - 1;
    });

    return { frames, phaseEnd };
  }

  function createSvgEl(tag, attrs = {}) {
    const el = document.createElementNS(SVG_NS, tag);
    Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
    return el;
  }

  function showTooltip(evt, html) {
    tooltip.innerHTML = html;
    tooltip.classList.remove("hidden");
    const rect = svg.parentElement.getBoundingClientRect();
    const left = Math.min(evt.clientX - rect.left + 14, rect.width - 270);
    const top = Math.max(evt.clientY - rect.top - 12, 10);
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }

  function hideTooltip() {
    tooltip.classList.add("hidden");
  }

  function renderFrame(idx) {
    if (!state.frames.length || !state.trace) return;
    state.currentFrameIdx = Math.max(0, Math.min(idx, state.frames.length - 1));
    const frame = state.frames[state.currentFrameIdx];
    const topo = state.trace.initial_topology;
    const totalNodes = topo.nodes.length;

    // Update Header & Controls
    stepSlider.value = String(state.currentFrameIdx);
    stepPill.textContent = `Step ${frame.step} / ${state.frames.length - 1}`;
    eventTypePill.textContent = frame.eventType;
    kpiCost.textContent = frame.totalCost.toFixed(2);
    kpiEdges.textContent = `${frame.mstEdges.size} / ${Math.max(0, totalNodes - 1)}`;
    kpiSteps.textContent = String(state.frames.length - 1);
    kpiStrategy.textContent = frame.strategy;
    stepNarrative.textContent = frame.narrative;

    if (frame.phase === 0) {
      phaseBadge.textContent = "FASE 1: KONDISI NORMAL";
      phaseBadge.className = "phase-badge phase-normal";
      canvasTitle.textContent = `Pembentukan MST Awal (${state.trace.metadata.algorithm})`;
    } else if (frame.phase === 1) {
      phaseBadge.textContent = "FASE 2: EVENT t1 — ASAP MENYEBAR KE RAMP";
      phaseBadge.className = "phase-badge phase-t1";
      canvasTitle.textContent = `Respons Gangguan t1 (${state.trace.metadata.algorithm})`;
    } else {
      phaseBadge.textContent = "FASE 3: EVENT t2 — BLOKADE TOTAL LOUNGE";
      phaseBadge.className = "phase-badge phase-t2";
      canvasTitle.textContent = `Respons Gangguan t2 (${state.trace.metadata.algorithm})`;
    }

    // Highlight active phase button
    document.getElementById("btnPhaseNormal").classList.toggle("active", frame.phase === 0);
    document.getElementById("btnPhaseT1").classList.toggle("active", frame.phase === 1);
    document.getElementById("btnPhaseT2").classList.toggle("active", frame.phase === 2);

    // Clear SVG
    svg.innerHTML = "";
    const edgesGroup = createSvgEl("g", { id: "edgesLayer" });
    const labelsGroup = createSvgEl("g", { id: "edgeLabelsLayer" });
    const nodesGroup = createSvgEl("g", { id: "nodesLayer" });
    svg.appendChild(edgesGroup);
    svg.appendChild(labelsGroup);
    svg.appendChild(nodesGroup);

    // 1. Gambar semua edge
    topo.edges.forEach((e) => {
      const k = edgeKey(e.from, e.to);
      const p1 = state.nodeCoords[e.from];
      const p2 = state.nodeCoords[e.to];
      const w = frame.edgeWeights[k];
      const inMst = frame.mstEdges.has(k);
      const isNew = frame.newEdge === k;
      const isAffected = frame.affectedEdge === k;
      const isBlocked = w >= 900;

      let stroke = "#94a3b8";
      let width = 1.8;
      let dash = "5 4";
      let opacity = 0.65;

      if (isAffected && !inMst) {
        stroke = "#dc2626";
        width = 4.2;
        dash = "8 5";
        opacity = 0.95;
      } else if (isBlocked) {
        stroke = "#991b1b";
        width = 3.0;
        dash = "3 4";
        opacity = 0.9;
      } else if (isNew) {
        stroke = "#2563eb";
        width = 5.2;
        dash = "";
        opacity = 1.0;
      } else if (inMst) {
        stroke = "#16a34a";
        width = 3.8;
        dash = "";
        opacity = 0.96;
      }

      const line = createSvgEl("line", {
        x1: p1.x,
        y1: p1.y,
        x2: p2.x,
        y2: p2.y,
        stroke,
        "stroke-width": width,
        "stroke-opacity": opacity,
        "stroke-linecap": "round",
      });
      if (dash) line.setAttribute("stroke-dasharray", dash);

      line.style.cursor = "pointer";
      line.addEventListener("mousemove", (evt) => {
        const status = isBlocked
          ? "BLOKADE TOTAL (Untenable)"
          : isNew
          ? "Sisi Baru / Pengganti MST"
          : inMst
          ? "Aktif di MST"
          : "Koridor Cadangan (Non-MST)";
        showTooltip(
          evt,
          `<strong>${nodeTag(e.from)} ↔ ${nodeTag(e.to)}</strong><br/>Bobot Risiko: <b>${w >= 900 ? "∞ (999.0)" : w.toFixed(2)}</b><br/>Status: ${status}`
        );
      });
      line.addEventListener("mouseleave", hideTooltip);
      edgesGroup.appendChild(line);

      // Badge bobot di titik tengah sisi
      const mx = (p1.x + p2.x) / 2;
      const my = (p1.y + p2.y) / 2;
      const txtStr = isBlocked ? "∞(999)" : w.toFixed(1);
      const pillW = isBlocked ? 42 : 30;
      const rect = createSvgEl("rect", {
        x: mx - pillW / 2,
        y: my - 8,
        width: pillW,
        height: 16,
        rx: 4,
        fill: isNew ? "#eff6ff" : isAffected || isBlocked ? "#fef2f2" : "#ffffff",
        "fill-opacity": 0.9,
        stroke: isNew ? "#93c5fd" : isAffected || isBlocked ? "#fca5a5" : "#e2e8f0",
        "stroke-width": 0.8,
      });
      const label = createSvgEl("text", {
        x: mx,
        y: my + 3.5,
        "text-anchor": "middle",
        "font-size": 9.5,
        "font-weight": isNew || inMst || isAffected ? "700" : "500",
        fill: isNew ? "#1d4ed8" : isAffected || isBlocked ? "#b91c1c" : "#334155",
      });
      label.textContent = txtStr;
      labelsGroup.appendChild(rect);
      labelsGroup.appendChild(label);
    });

    // 2. Gambar semua node
    topo.nodes.forEach((n) => {
      const p = state.nodeCoords[n.id];
      const st = nodeStyle(n);
      const g = createSvgEl("g", { transform: `translate(${p.x}, ${p.y})` });
      g.style.cursor = "pointer";

      // Halo Subtree A / B saat SUBTREE_IDENTIFIED
      if (frame.subtreeA && frame.subtreeA.has(n.id)) {
        g.appendChild(
          createSvgEl("circle", {
            r: 28,
            fill: "rgba(37, 99, 235, 0.16)",
            stroke: "#2563eb",
            "stroke-width": 2,
            "stroke-dasharray": "4 3",
          })
        );
      } else if (frame.subtreeB && frame.subtreeB.has(n.id)) {
        g.appendChild(
          createSvgEl("circle", {
            r: 28,
            fill: "rgba(147, 51, 234, 0.16)",
            stroke: "#9333ea",
            "stroke-width": 2,
            "stroke-dasharray": "4 3",
          })
        );
      }

      g.appendChild(
        createSvgEl("circle", {
          r: 21,
          fill: st.fill,
          stroke: "#0f172a",
          "stroke-width": 1.8,
        })
      );

      const [line1, line2] = shortLabel(n);
      const t1 = createSvgEl("text", {
        y: -2,
        "text-anchor": "middle",
        "font-size": 10.5,
        "font-weight": "800",
        fill: st.text,
      });
      t1.textContent = line1;

      const t2 = createSvgEl("text", {
        y: 10,
        "text-anchor": "middle",
        "font-size": 7.4,
        "font-weight": "600",
        fill: st.text,
      });
      t2.textContent = line2;

      g.appendChild(t1);
      g.appendChild(t2);

      g.addEventListener("mousemove", (evt) => {
        showTooltip(
          evt,
          `<strong>${n.label}</strong><br/>Status: <b>${st.riskText}</b><br/>Node ID: ${n.id} &bull; Koordinat: [${n.pos[0]}, ${n.pos[1]}]`
        );
      });
      g.addEventListener("mouseleave", hideTooltip);
      nodesGroup.appendChild(g);
    });
  }

  function stopPlayback() {
    if (state.timerId !== null) {
      clearInterval(state.timerId);
      state.timerId = null;
    }
    btnPlay.innerHTML = "&#9654; Play";
  }

  function togglePlayback() {
    if (state.timerId !== null) {
      stopPlayback();
      return;
    }
    if (state.currentFrameIdx >= state.frames.length - 1) {
      renderFrame(0);
    }
    btnPlay.innerHTML = "&#10074;&#10074; Pause";
    const delay = Number(speedSelect.value || 650);
    state.timerId = setInterval(() => {
      if (state.currentFrameIdx < state.frames.length - 1) {
        renderFrame(state.currentFrameIdx + 1);
      } else {
        stopPlayback();
      }
    }, delay);
  }

  function loadTraceObject(traceObj, jumpToPhaseEnd = 0) {
    stopPlayback();
    state.trace = traceObj;
    state.nodesById = {};
    traceObj.initial_topology.nodes.forEach((n) => {
      state.nodesById[n.id] = n;
    });
    state.nodeCoords = computeLayout(traceObj.initial_topology.nodes);

    const built = buildFrames(traceObj);
    state.frames = built.frames;
    state.phaseEndFrame = built.phaseEnd;

    stepSlider.max = String(Math.max(0, state.frames.length - 1));
    sliderMaxLabel.textContent = `Step ${Math.max(0, state.frames.length - 1)}`;

    const targetIdx =
      jumpToPhaseEnd !== null && state.phaseEndFrame[jumpToPhaseEnd] !== undefined
        ? state.phaseEndFrame[jumpToPhaseEnd]
        : 0;
    renderFrame(targetIdx);
  }

  function selectBundledAlgo(algoKey) {
    const bundle = window.CASE15_VISUALIZER_DATA;
    if (!bundle || !bundle.traces || !bundle.traces[algoKey]) return;
    state.activeAlgo = algoKey;
    document.querySelectorAll(".algo-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.algo === algoKey);
    });
    const currentPhase = state.frames[state.currentFrameIdx]
      ? state.frames[state.currentFrameIdx].phase
      : 0;
    loadTraceObject(bundle.traces[algoKey], currentPhase);
  }

  // Event Listeners
  document.getElementById("btnAlgoAdvance").addEventListener("click", () => selectBundledAlgo("subtree_repair"));
  document.getElementById("btnAlgoBasic").addEventListener("click", () => selectBundledAlgo("static_kruskal"));

  document.getElementById("btnPhaseNormal").addEventListener("click", () => {
    stopPlayback();
    renderFrame(state.phaseEndFrame[0] || 0);
  });
  document.getElementById("btnPhaseT1").addEventListener("click", () => {
    stopPlayback();
    renderFrame(state.phaseEndFrame[1] || state.frames.length - 1);
  });
  document.getElementById("btnPhaseT2").addEventListener("click", () => {
    stopPlayback();
    renderFrame(state.phaseEndFrame[2] || state.frames.length - 1);
  });

  document.getElementById("btnReset").addEventListener("click", () => {
    stopPlayback();
    renderFrame(0);
  });
  document.getElementById("btnPrev").addEventListener("click", () => {
    stopPlayback();
    renderFrame(state.currentFrameIdx - 1);
  });
  document.getElementById("btnNext").addEventListener("click", () => {
    stopPlayback();
    renderFrame(state.currentFrameIdx + 1);
  });
  btnPlay.addEventListener("click", togglePlayback);

  speedSelect.addEventListener("change", () => {
    if (state.timerId !== null) {
      stopPlayback();
      togglePlayback();
    }
  });

  stepSlider.addEventListener("input", (e) => {
    stopPlayback();
    renderFrame(Number(e.target.value));
  });

  document.getElementById("jsonFileInput").addEventListener("change", (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (evt) => {
      try {
        const parsed = JSON.parse(evt.target.result);
        document.querySelectorAll(".algo-btn").forEach((b) => b.classList.remove("active"));
        loadTraceObject(parsed, 0);
      } catch (err) {
        alert("File JSON tidak valid: " + err.message);
      }
    };
    reader.readAsText(file);
  });

  // Keyboard shortcuts (Space = Play/Pause, Left/Right = Prev/Next)
  window.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
    if (e.code === "Space") {
      e.preventDefault();
      togglePlayback();
    } else if (e.code === "ArrowRight") {
      stopPlayback();
      renderFrame(state.currentFrameIdx + 1);
    } else if (e.code === "ArrowLeft") {
      stopPlayback();
      renderFrame(state.currentFrameIdx - 1);
    }
  });

  // Boot
  window.addEventListener("DOMContentLoaded", () => {
    const bundle = window.CASE15_VISUALIZER_DATA;
    if (bundle) {
      if (window.renderComparisonDashboard) {
        window.renderComparisonDashboard(
          document.getElementById("comparisonDashboard"),
          bundle.benchmark
        );
      }
      selectBundledAlgo("subtree_repair");
    } else {
      stepNarrative.textContent =
        "Bundle data belum dibuat. Jalankan: python -m scripts.export_web_visualizer";
    }
  });
})();
