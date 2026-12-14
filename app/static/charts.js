const CS = getComputedStyle(document.documentElement), v = (n) => CS.getPropertyValue(n).trim();
const light = document.documentElement.dataset.theme === "light";
const T = { fg: v("--fg"), dim: v("--dim"), dim2: v("--dim2"), card: v("--card"), text: v("--text"), w1: v("--w1"), w3: v("--w3"),
  bar: light ? "#D4D4D8" : "#27272A", barLine: light ? "#A1A1AA" : "#52525B", fill: light ? "rgba(0,0,0,0.06)" : "rgba(255,255,255,0.10)",
  fill0: light ? "rgba(0,0,0,0)" : "rgba(255,255,255,0)" };
// Графіки Chart.js (темна тема). Дані надходять із сервера як JSON.
const data = JSON.parse(document.getElementById("chart-data").textContent);
const MONO = '"JetBrains Mono", "Geist Mono", ui-monospace, Menlo, Consolas, monospace';
const fmt = new Intl.NumberFormat("uk-UA", { maximumFractionDigits: 0 });
const GRID = T.w1;

Chart.defaults.color = T.dim;
Chart.defaults.font.family = 'Inter, "Segoe UI", system-ui, sans-serif';
Chart.defaults.borderColor = GRID;
Chart.defaults.maintainAspectRatio = false;
Chart.defaults.plugins.legend.labels.usePointStyle = true;
Chart.defaults.plugins.legend.labels.boxWidth = 8;
Object.assign(Chart.defaults.plugins.tooltip, {
  backgroundColor: T.card, borderColor: T.w3, borderWidth: 1,
  padding: 12, cornerRadius: 10, titleColor: T.fg, bodyColor: T.text, boxPadding: 5,
});
Chart.defaults.plugins.tooltip.callbacks.label = (c) =>
  ` ${c.dataset.label ? c.dataset.label + ": " : c.label + ": "}${fmt.format(c.parsed.y ?? c.parsed)}`;

const title = (text) => ({ display: true, text, align: "start", color: T.text,
  font: { size: 14, weight: "600" }, padding: { bottom: 14 } });
const scales = {
  x: { grid: { display: false }, border: { display: false }, ticks: { color: T.dim2, maxRotation: 0, autoSkip: true, font: { family: MONO, size: 11 } } },
  y: { grid: { color: GRID, drawTicks: false }, border: { display: false },
       ticks: { maxTicksLimit: 4, padding: 10, color: T.dim2, font: { family: MONO, size: 11 }, callback: (v) => fmt.format(v) } },
};
const gradient = (stops) => (ctx) => {
  const a = ctx.chart.chartArea;
  if (!a) return null;
  const g = ctx.chart.ctx.createLinearGradient(0, a.top, 0, a.bottom);
  stops.forEach(([p, c]) => g.addColorStop(p, c));
  return g;
};
const topRound = { topLeft: 3, topRight: 3, bottomLeft: 0, bottomRight: 0 };

new Chart(document.getElementById("chart-flow"), {
  type: "bar",
  data: { labels: data.labels, datasets: [
    { label: "Доходи", data: data.income, borderWidth: 0, borderRadius: topRound, borderSkipped: false, maxBarThickness: 24,
      backgroundColor: gradient([[0, "#10B981"], [1, "rgba(16,185,129,0.25)"]]) },
    { label: "Витрати", data: data.expense, backgroundColor: T.bar, borderColor: T.barLine,
      borderWidth: { top: 1, right: 0, bottom: 0, left: 0 }, borderRadius: topRound, borderSkipped: false, maxBarThickness: 24 },
  ] },
  options: { scales, plugins: { title: title("Доходи та витрати"), legend: { align: "end" } } },
});

// Клік по точці прибутку: топ-3 витрат періоду (пояснення провалу)
async function showTopExpenses(_event, elements) {
  if (!elements.length) return;
  const i = elements[0].index;
  const rows = await (await fetch(`/api/top-expenses?period=${data.starts[i]}&group=${data.group}&cur=${data.cur}`)).json();
  document.getElementById("drill-title").textContent = `Найбільші витрати періоду ${data.labels[i]}`;
  document.getElementById("drill-list").replaceChildren(...rows.map((r) => {
    const li = document.createElement("li");
    li.textContent = `${r.name}: ${fmt.format(r.amount)} ${data.cur}`;   // textContent — без ризику XSS
    return li;
  }));
  document.getElementById("drill").hidden = false;
}
const isAnomaly = (i) => data.anomalies.includes(i);
new Chart(document.getElementById("chart-profit"), {
  type: "line",
  data: { labels: data.labels, datasets: [{
    label: "Чистий прибуток", data: data.profit, borderColor: T.fg, borderWidth: 2, tension: 0.35, fill: true,
    backgroundColor: gradient([[0, T.fill], [1, T.fill0]]),
    pointRadius: data.labels.map((_, i) => (isAnomaly(i) ? 4 : 0)), pointHoverRadius: 6,
    pointBackgroundColor: data.labels.map((_, i) => (isAnomaly(i) ? "#EF4444" : T.fg)),
    pointBorderColor: data.labels.map((_, i) => (isAnomaly(i) ? "#EF4444" : T.fg)),
  }] },
  options: { scales, onClick: showTopExpenses, interaction: { mode: "index", intersect: false },
    plugins: { title: title("Динаміка чистого прибутку"), legend: { display: false } } },
});

// Підсумок усіх витрат у центрі кільцевої діаграми
const centerText = { id: "centerText", afterDraw(chart) {
  const { ctx, chartArea: a } = chart;
  const total = chart.data.datasets[0].data.reduce((s, v) => s + v, 0);
  const x = (a.left + a.right) / 2, y = (a.top + a.bottom) / 2;
  ctx.save(); ctx.textAlign = "center";
  ctx.fillStyle = T.dim; ctx.font = `10px ${MONO}`; ctx.fillText("УСЬОГО ВИТРАТ", x, y - 6);
  ctx.fillStyle = T.fg; ctx.font = `600 18px ${MONO}`; ctx.fillText(fmt.format(total), x, y + 16);
  ctx.restore();
} };
const DONUT = ["#10B981", "#D4D4D8", T.dim2];      // решта категорій — темний сланець
new Chart(document.getElementById("chart-structure"), {
  type: "doughnut",
  data: { labels: data.cat_labels, datasets: [{ data: data.cat_values, borderWidth: 3, borderColor: T.card, hoverOffset: 6,
    backgroundColor: data.cat_values.map((_, i) => DONUT[i] || T.bar) }] },
  options: { cutout: "76%", plugins: { title: title("Структура витрат"), legend: { position: "bottom" } } },
  plugins: [centerText],
});
