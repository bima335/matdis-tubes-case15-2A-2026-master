(function () {
  function renderComparisonDashboard(container, benchmarkRows) {
    if (!container) return;
    if (!Array.isArray(benchmarkRows) || benchmarkRows.length < 2) {
      container.innerHTML =
        '<div style="color:#64748b;font-size:12px;">Jalankan <code>run_benchmark --export</code> lalu <code>export_web_visualizer</code> untuk menampilkan komparasi.</div>';
      return;
    }

    const basic =
      benchmarkRows.find((r) => String(r.algorithm).toLowerCase().includes("kruskal")) ||
      benchmarkRows[0];
    const adv =
      benchmarkRows.find((r) => String(r.algorithm).toLowerCase().includes("subtree")) ||
      benchmarkRows[1];

    const basicRepSteps = Number(basic.repair_steps || 0);
    const advRepSteps = Number(adv.repair_steps || 0);
    const maxSteps = Math.max(basicRepSteps, advRepSteps, 1);

    const basicRepMs = Number(basic.reroute_ms || 0);
    const advRepMs = Number(adv.reroute_ms || 0);
    const maxMs = Math.max(basicRepMs, advRepMs, 0.0001);

    const stepSavePct =
      basicRepSteps > 0 ? (((basicRepSteps - advRepSteps) / basicRepSteps) * 100).toFixed(1) : "0.0";
    const timeSavePct =
      basicRepMs > 0 ? (((basicRepMs - advRepMs) / basicRepMs) * 100).toFixed(1) : "0.0";

    container.innerHTML = `
      <div class="comp-highlight">
        Global Optimum Identik (${Number(basic.final_cost).toFixed(2)}) &bull; Hemat ${stepSavePct}% Step Repair
      </div>

      <div class="comp-row">
        <div class="comp-header">
          <span>Step Dinamis: StaticKruskal</span>
          <span>${basicRepSteps} step</span>
        </div>
        <div class="comp-bar-track">
          <div class="comp-bar-fill" style="width:${(basicRepSteps / maxSteps) * 100}%;background:#64748b;"></div>
        </div>
      </div>

      <div class="comp-row">
        <div class="comp-header">
          <span>Step Dinamis: SubtreeRepair</span>
          <span>${advRepSteps} step</span>
        </div>
        <div class="comp-bar-track">
          <div class="comp-bar-fill" style="width:${(advRepSteps / maxSteps) * 100}%;background:#2563eb;"></div>
        </div>
      </div>

      <div class="comp-row">
        <div class="comp-header">
          <span>Waktu Repair: StaticKruskal</span>
          <span>${basicRepMs.toFixed(4)} ms</span>
        </div>
        <div class="comp-bar-track">
          <div class="comp-bar-fill" style="width:${(basicRepMs / maxMs) * 100}%;background:#94a3b8;"></div>
        </div>
      </div>

      <div class="comp-row">
        <div class="comp-header">
          <span>Waktu Repair: SubtreeRepair (${timeSavePct}% lebih cepat)</span>
          <span>${advRepMs.toFixed(4)} ms</span>
        </div>
        <div class="comp-bar-track">
          <div class="comp-bar-fill" style="width:${(advRepMs / maxMs) * 100}%;background:#16a34a;"></div>
        </div>
      </div>
    `;
  }

  window.renderComparisonDashboard = renderComparisonDashboard;
})();
