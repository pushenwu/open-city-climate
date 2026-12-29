"""Dashboard generation: build a self-contained HTML data page.

The page embeds pre-aggregated JSON and renders charts with vanilla JS + SVG.
No CDN, no build step, no network at view time -- it opens from disk or from
GitHub Pages and just works.

Deliberately no map: the dataset carries Chinese city coordinates, and drawing
them on a map would require map-compliance review. Every chart here is
non-geographic (time series, seasonal cycle, distributions, scatter).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from .config import Config

MONTH_LABELS = ["1月", "2月", "3月", "4月", "5月", "6月",
                "7月", "8月", "9月", "10月", "11月", "12月"]


def _round(value: Any, digits: int = 2) -> Any:
    if value is None or pd.isna(value):
        return None
    return round(float(value), digits)


def build_monthly_climatology(weather: pd.DataFrame) -> list[dict[str, Any]]:
    """Mean seasonal cycle per city, averaged across all available years."""
    grp = weather.groupby(["city_id", "month"], as_index=False).agg(
        temp_mean=("temperature_2m_mean", "mean"),
        temp_max=("temperature_2m_max", "mean"),
        temp_min=("temperature_2m_min", "mean"),
        precip_daily=("precipitation_sum", "mean"),
        sunshine_daily=("sunshine_hours", "mean"),
        days=("date", "size"),
    )
    out: list[dict[str, Any]] = []
    for r in grp.itertuples(index=False):
        out.append(
            {
                "city_id": r.city_id,
                "month": int(r.month),
                "temp_mean": _round(r.temp_mean),
                "temp_max": _round(r.temp_max),
                "temp_min": _round(r.temp_min),
                "precip_daily": _round(r.precip_daily),
                "sunshine_daily": _round(r.sunshine_daily),
                "days": int(r.days),
            }
        )
    return out


# Annual columns that must stay integers (day counts, not measurements).
_ANNUAL_INT_KEYS = {
    "year", "days_observed", "precip_days", "snow_days",
    "hot_days", "frost_days", "qc_flagged_days",
}


def build_annual(annual: pd.DataFrame) -> list[dict[str, Any]]:
    keep = [
        "city_id", "year", "coverage_pct", "days_observed",
        "temp_mean_c", "temp_max_c", "temp_min_c",
        "precipitation_total_mm", "sunshine_hours_total",
        "precip_days", "snow_days", "hot_days", "frost_days",
        "heating_degree_days", "cooling_degree_days",
        "wind_speed_max_kmh", "qc_flagged_days",
    ]
    cols = [c for c in keep if c in annual.columns]
    out: list[dict[str, Any]] = []
    for r in annual[cols].itertuples(index=False):
        rec = r._asdict()
        row: dict[str, Any] = {}
        for k, v in rec.items():
            if k in _ANNUAL_INT_KEYS:
                row[k] = int(v)
            elif isinstance(v, str):
                row[k] = v
            else:
                row[k] = _round(v)
        out.append(row)
    return out


def build_cities(city_dim: pd.DataFrame, country_dim: pd.DataFrame) -> list[dict[str, Any]]:
    cdim = country_dim.set_index("country_iso3") if not country_dim.empty else None
    out: list[dict[str, Any]] = []
    for r in city_dim.itertuples(index=False):
        country = None
        if cdim is not None and r.country_iso3 in cdim.index:
            row = cdim.loc[r.country_iso3]
            country = {
                "name": _clean(row.get("country_name")),
                "region": _clean(row.get("region")),
                "income_level": _clean(row.get("income_level")),
            }
        out.append(
            {
                "city_id": r.city_id,
                "name": r.city_name,
                "name_zh": r.city_name_zh,
                "country_iso3": r.country_iso3,
                "timezone": r.timezone,
                "is_capital": bool(r.is_capital),
                "grid_elevation_m": _round(r.grid_elevation_m, 1),
                "coordinate_snap_km": _round(r.coordinate_snap_km, 2),
                "row_count": int(r.row_count),
                "first_date": str(r.first_date),
                "last_date": str(r.last_date),
                "country": country,
                "notes": _clean(getattr(r, "notes", None)),
            }
        )
    return out


def _clean(value: Any) -> Any:
    if value is None or (isinstance(value, float) and pd.isna(value)) or pd.isna(value):
        return None
    return value


def build_indicators(indicators: pd.DataFrame) -> dict[str, Any]:
    """Indicator values keyed by country and year, plus label metadata."""
    labels: dict[str, dict[str, str]] = {}
    values: dict[str, dict[str, dict[str, float]]] = {}

    for r in indicators.itertuples(index=False):
        labels.setdefault(
            r.indicator_name,
            {"label": r.indicator_label, "unit": r.unit, "id": r.indicator_id},
        )
        if pd.isna(r.value):
            continue
        values.setdefault(r.country_iso3, {}).setdefault(str(int(r.year)), {})[
            r.indicator_name
        ] = _round(r.value, 3)

    missing = (
        indicators.groupby("indicator_name")["is_missing"]
        .mean()
        .mul(100)
        .round(1)
        .to_dict()
    )
    return {"labels": labels, "values": values, "missing_pct": missing}


def build_qc(weather: pd.DataFrame) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for s in weather.loc[weather["qc_flags"].ne(""), "qc_flags"]:
        for code in str(s).split(";"):
            counts[code] = counts.get(code, 0) + 1

    by_city = (
        weather[weather["qc_flag_count"] > 0]
        .groupby("city_id")
        .size()
        .sort_values(ascending=False)
        .head(15)
        .to_dict()
    )

    polar = (
        weather[weather["polar_condition"].isin(["polar_night", "midnight_sun"])]
        .groupby(["city_id", "polar_condition"])
        .size()
    )
    polar_out = [{"city_id": cid, "condition": cond, "days": int(n)}
                 for (cid, cond), n in polar.items()]

    dst = (
        weather[weather["dst_offset_mismatch"]]
        .groupby("city_id")
        .size()
        .sort_values(ascending=False)
        .to_dict()
    )

    return {
        "total_rows": int(len(weather)),
        "flagged_rows": int((weather["qc_flag_count"] > 0).sum()),
        "counts": dict(sorted(counts.items(), key=lambda kv: -kv[1])),
        "by_city": {k: int(v) for k, v in by_city.items()},
        "polar": polar_out,
        "dst_by_city": {k: int(v) for k, v in dst.items()},
    }


def build_payload(
    weather: pd.DataFrame,
    annual: pd.DataFrame,
    city_dim: pd.DataFrame,
    country_dim: pd.DataFrame,
    indicators: pd.DataFrame,
) -> dict[str, Any]:
    """Assemble the JSON payload embedded in the dashboard.

    Counts are derived from the data frames rather than from config, so the
    page can never disagree with the tables it was built from.
    """
    return {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "city_count": int(city_dim["city_id"].nunique()),
            "country_count": int(country_dim["country_iso3"].nunique()),
            "indicator_count": int(indicators["indicator_id"].nunique()),
            "weather_rows": int(len(weather)),
            "annual_rows": int(len(annual)),
            "indicator_rows": int(len(indicators)),
            "date_min": str(weather["date"].min().date()),
            "date_max": str(weather["date"].max().date()),
            "year_min": int(weather["year"].min()),
            "year_max": int(weather["year"].max()),
        },
        "month_labels": MONTH_LABELS,
        "cities": build_cities(city_dim, country_dim),
        "monthly": build_monthly_climatology(weather),
        "annual": build_annual(annual),
        "indicators": build_indicators(indicators),
        "qc": build_qc(weather),
    }


def _embed(payload: dict[str, Any]) -> str:
    """Serialise to JSON that is safe to place inside a <script> block."""
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return blob.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def write_dashboard(
    cfg: Config,
    weather: pd.DataFrame,
    annual: pd.DataFrame,
    city_dim: pd.DataFrame,
    country_dim: pd.DataFrame,
    indicators: pd.DataFrame,
) -> str:
    payload = build_payload(weather, annual, city_dim, country_dim, indicators)
    html = TEMPLATE.replace("__DATA_JSON__", _embed(payload))
    cfg.docs_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.docs_dir / "dashboard.html"
    path.write_text(html, encoding="utf-8")
    return str(path)


TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>open-city-climate · 数据看板</title>
<style>
:root {
  --bg: #f6f7f9;
  --panel: #ffffff;
  --ink: #1b1f24;
  --muted: #667085;
  --line: #e3e6ea;
  --accent: #2f6fed;
  --accent-soft: #e8f0fe;
  --warm: #d9480f;
  --cool: #1971c2;
  --grid: #eef0f3;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #14171c;
    --panel: #1c2027;
    --ink: #e8eaed;
    --muted: #98a2b3;
    --line: #2c323b;
    --accent: #6ea0ff;
    --accent-soft: #23324f;
    --warm: #ff9b6b;
    --cool: #6cb4ff;
    --grid: #262b33;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 15px/1.6 -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
}
header {
  padding: 28px 24px 20px;
  border-bottom: 1px solid var(--line);
  background: var(--panel);
}
h1 { margin: 0 0 6px; font-size: 22px; letter-spacing: .2px; }
.sub { color: var(--muted); font-size: 13px; }
main { max-width: 1180px; margin: 0 auto; padding: 24px; }
.kpis {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px;
  margin-bottom: 24px;
}
.kpi {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 14px 16px;
}
.kpi .v { font-size: 24px; font-weight: 650; }
.kpi .k { color: var(--muted); font-size: 12px; margin-top: 2px; }
.card {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 18px 20px 20px;
  margin-bottom: 20px;
}
.card h2 { margin: 0 0 4px; font-size: 16px; }
.card .hint { color: var(--muted); font-size: 12.5px; margin-bottom: 14px; }
.controls { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 14px; }
select, button {
  font: inherit;
  font-size: 13px;
  color: var(--ink);
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 7px;
  padding: 6px 10px;
}
button { cursor: pointer; }
button.active { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
.chip {
  font-size: 12px;
  padding: 4px 9px;
  border-radius: 999px;
  border: 1px solid var(--line);
  cursor: pointer;
  user-select: none;
}
.chip.on { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); }
svg { display: block; width: 100%; height: auto; }
.axis text { fill: var(--muted); font-size: 11px; }
.axis line, .axis path { stroke: var(--line); }
.grid line { stroke: var(--grid); }
.legend { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 10px; font-size: 12px; color: var(--muted); }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 5px; vertical-align: -1px; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
@media (max-width: 820px) { .two { grid-template-columns: 1fr; } }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--line); }
th { color: var(--muted); font-weight: 600; font-size: 12px; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
.note { color: var(--muted); font-size: 12px; margin-top: 10px; }
footer { color: var(--muted); font-size: 12px; padding: 8px 24px 32px; text-align: center; }
a { color: var(--accent); }
</style>
</head>
<body>
<header>
  <h1>open-city-climate · 数据看板</h1>
  <div class="sub" id="sub"></div>
</header>
<main>
  <div class="kpis" id="kpis"></div>

  <section class="card">
    <h2>年平均气温趋势</h2>
    <div class="hint">点击城市名切换显示。数据为 ERA5 再分析，非站点实测。</div>
    <div class="chips" id="cityChips"></div>
    <div id="trend"></div>
    <div class="legend" id="trendLegend"></div>
  </section>

  <section class="card">
    <h2>季节循环</h2>
    <div class="hint">选中城市的逐月气候态（跨所有年份平均）。</div>
    <div class="controls">
      <select id="seasonCity"></select>
      <button id="btnTemp" class="active">气温</button>
      <button id="btnPrecip">降水</button>
      <button id="btnSun">日照</button>
    </div>
    <div id="season"></div>
    <div class="note" id="seasonNote"></div>
  </section>

  <div class="two">
    <section class="card">
      <h2>采暖 / 制冷度日</h2>
      <div class="hint">基准 18°C。反映供暖与制冷需求。</div>
      <div id="degree"></div>
    </section>
    <section class="card">
      <h2>高温 / 霜冻天数</h2>
      <div class="hint">最高温 ≥30°C 记为高温日，最低温 &lt;0°C 记为霜冻日。</div>
      <div id="extremes"></div>
    </section>
  </div>

  <section class="card">
    <h2>数据质量标记</h2>
    <div class="hint">标记只提示复核，不删改任何数值。</div>
    <div id="qc"></div>
    <div class="note" id="qcNote"></div>
  </section>

  <section class="card">
    <h2>国家指标散点</h2>
    <div class="hint">World Bank 年度指标。空心点表示该年无观测。</div>
    <div class="controls">
      <select id="indX"></select>
      <select id="indY"></select>
      <select id="indYear"></select>
    </div>
    <div id="scatter"></div>
    <div class="note" id="scatterNote"></div>
  </section>

  <section class="card">
    <h2>城市维度表</h2>
    <div class="hint">网格吸附距离 = 请求坐标与 ERA5 采样网格中心的距离。</div>
    <div style="overflow-x:auto"><table id="cityTable"></table></div>
  </section>
</main>
<footer>
  数据来源：Open-Meteo Historical Weather API（ERA5，CC BY 4.0）·
  World Bank Open Data（CC BY 4.0）· 代码 MIT
</footer>

<script>
const DATA = __DATA_JSON__;

// ---------- helpers ----------
const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const fmt = (v, d = 1) => (v === null || v === undefined || Number.isNaN(v)) ? "–" : Number(v).toFixed(d);
const PALETTE = ["#2f6fed","#d9480f","#2f9e44","#9c36b5","#e8590c","#0c8599","#c2255c","#5c7cfa","#66a80f","#f08c00"];

function el(tag, attrs = {}, parent = null) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
}
function svgRoot(host, w, h) {
  host.innerHTML = "";
  const s = el("svg", { viewBox: `0 0 ${w} ${h}`, role: "img" }, host);
  return s;
}
function niceTicks(min, max, count = 5) {
  if (min === max) { min -= 1; max += 1; }
  const span = max - min;
  const raw = span / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw) || mag * 10;
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const ticks = [];
  for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Number(v.toFixed(10)));
  return { lo, hi, ticks };
}
function drawAxes(s, x0, y0, w, h, xt, yt, xLabel, yLabel) {
  const g = el("g", { class: "axis" }, s);
  yt.ticks.forEach(t => {
    const y = y0 + h - (t - yt.lo) / (yt.hi - yt.lo) * h;
    el("line", { x1: x0, x2: x0 + w, y1: y, y2: y, class: "grid" }, s);
    const tx = el("text", { x: x0 - 8, y: y + 4, "text-anchor": "end" }, g);
    tx.textContent = fmt(t, Math.abs(t) < 10 && t % 1 !== 0 ? 1 : 0);
  });
  xt.ticks.forEach(t => {
    const x = x0 + (t - xt.lo) / (xt.hi - xt.lo) * w;
    const tx = el("text", { x: x, y: y0 + h + 18, "text-anchor": "middle" }, g);
    tx.textContent = t;
  });
  if (yLabel) {
    const t = el("text", { x: x0 - 46, y: y0 - 10, "text-anchor": "start" }, g);
    t.textContent = yLabel; t.setAttribute("fill", "var(--muted)");
  }
  if (xLabel) {
    const t = el("text", { x: x0 + w, y: y0 + h + 36, "text-anchor": "end" }, g);
    t.textContent = xLabel; t.setAttribute("fill", "var(--muted)");
  }
}

// ---------- charts ----------
function lineChart(host, series, opts = {}) {
  const W = 900, H = opts.height || 340, m = { t: 20, r: 20, b: 44, l: 56 };
  const w = W - m.l - m.r, h = H - m.t - m.b;
  const s = svgRoot(host, W, H);

  const allX = series.flatMap(d => d.points.map(p => p[0]));
  const allY = series.flatMap(d => d.points.map(p => p[1])).filter(v => v !== null);
  if (!allX.length || !allY.length) {
    const t = el("text", { x: W / 2, y: H / 2, "text-anchor": "middle", fill: "var(--muted)" }, s);
    t.textContent = "无数据"; return;
  }
  const xt = niceTicks(Math.min(...allX), Math.max(...allX), 8);
  const yt = niceTicks(Math.min(...allY), Math.max(...allY), 5);
  drawAxes(s, m.l, m.t, w, h, xt, yt, opts.xLabel, opts.yLabel);

  const sx = v => m.l + (v - xt.lo) / (xt.hi - xt.lo) * w;
  const sy = v => m.t + h - (v - yt.lo) / (yt.hi - yt.lo) * h;

  series.forEach((d, i) => {
    const color = d.color || PALETTE[i % PALETTE.length];
    const pts = d.points.filter(p => p[1] !== null);
    if (pts.length > 1) {
      el("path", {
        d: "M" + pts.map(p => `${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join("L"),
        fill: "none", stroke: color, "stroke-width": 2, "stroke-linejoin": "round",
      }, s);
    }
    pts.forEach(p => {
      const c = el("circle", { cx: sx(p[0]), cy: sy(p[1]), r: 3, fill: color }, s);
      const tt = el("title", {}, c);
      tt.textContent = `${d.name} ${p[0]}: ${fmt(p[1], 2)}`;
    });
  });
}

function barChart(host, items, opts = {}) {
  const W = opts.width || 520, H = opts.height || 300, m = { t: 16, r: 16, b: 62, l: 52 };
  const w = W - m.l - m.r, h = H - m.t - m.b;
  const s = svgRoot(host, W, H);
  if (!items.length) return;
  const vals = items.flatMap(d => [d.a, d.b].filter(v => v !== null && v !== undefined));
  const yt = niceTicks(Math.min(0, ...vals), Math.max(...vals), 4);
  drawAxes(s, m.l, m.t, w, h, { lo: 0, hi: items.length, ticks: [] }, yt, "", opts.yLabel);

  const band = w / items.length;
  const bw = Math.min(18, band * 0.34);
  const sy = v => m.t + h - (v - yt.lo) / (yt.hi - yt.lo) * h;
  const zero = sy(0);

  items.forEach((d, i) => {
    const cx = m.l + band * (i + 0.5);
    [[d.a, opts.colorA], [d.b, opts.colorB]].forEach(([v, color], k) => {
      if (v === null || v === undefined) return;
      const x = cx + (k === 0 ? -bw - 1 : 1);
      const y = sy(v);
      const rect = el("rect", {
        x, y: Math.min(y, zero), width: bw, height: Math.abs(zero - y),
        fill: color, rx: 2,
      }, s);
      const tt = el("title", {}, rect);
      tt.textContent = `${d.label} ${k === 0 ? opts.nameA : opts.nameB}: ${fmt(v, 1)}`;
    });
    const t = el("text", { x: cx, y: m.t + h + 16, "text-anchor": "end", class: "axis",
      transform: `rotate(-32 ${cx} ${m.t + h + 16})` }, s);
    t.textContent = d.label;
  });
}

function hBarChart(host, items, opts = {}) {
  const W = 900, rowH = 26, m = { t: 10, r: 60, b: 10, l: 230 };
  const H = m.t + m.b + rowH * items.length;
  const w = W - m.l - m.r, h = H - m.t - m.b;
  const s = svgRoot(host, W, H);
  if (!items.length) {
    const t = el("text", { x: W / 2, y: H / 2, "text-anchor": "middle", fill: "var(--muted)" }, s);
    t.textContent = "无标记"; return;
  }
  const max = Math.max(...items.map(d => d.value));
  items.forEach((d, i) => {
    const y = m.t + i * rowH;
    const label = el("text", { x: m.l - 10, y: y + rowH / 2 + 4, "text-anchor": "end", class: "axis" }, s);
    label.textContent = d.label;
    const bw = Math.max(2, d.value / max * w);
    const rect = el("rect", { x: m.l, y: y + 5, width: bw, height: rowH - 12,
      fill: opts.color || "var(--accent)", rx: 3 }, s);
    const tt = el("title", {}, rect);
    tt.textContent = `${d.label}: ${d.value.toLocaleString()}`;
    const v = el("text", { x: m.l + bw + 8, y: y + rowH / 2 + 4, class: "axis" }, s);
    v.textContent = d.value.toLocaleString();
  });
}

function scatterChart(host, points, opts = {}) {
  const W = 900, H = 380, m = { t: 20, r: 24, b: 46, l: 62 };
  const w = W - m.l - m.r, h = H - m.t - m.b;
  const s = svgRoot(host, W, H);
  const real = points.filter(p => p.x !== null && p.y !== null);
  if (!real.length) {
    const t = el("text", { x: W / 2, y: H / 2, "text-anchor": "middle", fill: "var(--muted)" }, s);
    t.textContent = "该年份无观测"; return;
  }
  const xt = niceTicks(Math.min(...real.map(p => p.x)), Math.max(...real.map(p => p.x)), 6);
  const yt = niceTicks(Math.min(...real.map(p => p.y)), Math.max(...real.map(p => p.y)), 5);
  drawAxes(s, m.l, m.t, w, h, xt, yt, opts.xLabel, opts.yLabel);
  const sx = v => m.l + (v - xt.lo) / (xt.hi - xt.lo) * w;
  const sy = v => m.t + h - (v - yt.lo) / (yt.hi - yt.lo) * h;

  points.forEach(p => {
    if (p.x === null || p.y === null) return;
    const c = el("circle", {
      cx: sx(p.x), cy: sy(p.y), r: 5,
      fill: p.color || "var(--accent)", "fill-opacity": 0.75,
      stroke: "var(--panel)", "stroke-width": 1.5,
    }, s);
    const tt = el("title", {}, c);
    tt.textContent = `${p.label}\n${opts.xLabel}: ${fmt(p.x, 2)}\n${opts.yLabel}: ${fmt(p.y, 2)}`;
    const t = el("text", { x: sx(p.x) + 7, y: sy(p.y) + 3, class: "axis" }, s);
    t.textContent = p.label;
  });
}

// ---------- data prep ----------
const cityById = Object.fromEntries(DATA.cities.map(c => [c.city_id, c]));
const cityLabel = c => `${c.name_zh} ${c.name}`;
const annualByCity = {};
DATA.annual.forEach(r => (annualByCity[r.city_id] ||= []).push(r));
Object.values(annualByCity).forEach(a => a.sort((x, y) => x.year - y.year));
const monthlyByCity = {};
DATA.monthly.forEach(r => (monthlyByCity[r.city_id] ||= []).push(r));
Object.values(monthlyByCity).forEach(a => a.sort((x, y) => x.month - y.month));

// ---------- header / kpis ----------
const M = DATA.meta;
$("sub").textContent = `${M.city_count} 个城市 · ${M.country_count} 个国家 · ${M.weather_rows.toLocaleString()} 行逐日观测 · ${M.date_min} 至 ${M.date_max}`;
const kpis = [
  ["逐日观测", M.weather_rows.toLocaleString()],
  ["年度记录", M.annual_rows.toLocaleString()],
  ["指标记录", M.indicator_rows.toLocaleString()],
  ["年份跨度", `${M.year_min}–${M.year_max}`],
  ["QC 标记行", DATA.qc.flagged_rows.toLocaleString()],
  ["标记占比", (DATA.qc.flagged_rows / DATA.qc.total_rows * 100).toFixed(2) + "%"],
];
$("kpis").innerHTML = kpis.map(([k, v]) => `<div class="kpi"><div class="v">${v}</div><div class="k">${k}</div></div>`).join("");

// ---------- trend ----------
const defaultCities = DATA.cities.slice(0, 6).map(c => c.city_id);
let selected = new Set(defaultCities);

function renderChips() {
  const host = $("cityChips");
  host.innerHTML = "";
  DATA.cities.forEach(c => {
    const chip = document.createElement("span");
    chip.className = "chip" + (selected.has(c.city_id) ? " on" : "");
    chip.textContent = c.name_zh;
    chip.title = `${c.name} · ${c.timezone}`;
    chip.onclick = () => {
      if (selected.has(c.city_id)) { if (selected.size > 1) selected.delete(c.city_id); }
      else selected.add(c.city_id);
      renderChips(); renderTrend();
    };
    host.appendChild(chip);
  });
}
function renderTrend() {
  const ids = [...selected];
  const series = ids.map((id, i) => ({
    name: cityLabel(cityById[id]),
    color: PALETTE[i % PALETTE.length],
    points: (annualByCity[id] || []).map(r => [r.year, r.temp_mean_c]),
  }));
  lineChart($("trend"), series, { yLabel: "年平均气温 (°C)", xLabel: "年份", height: 360 });
  $("trendLegend").innerHTML = series.map(d =>
    `<span><i style="background:${d.color}"></i>${d.name}</span>`).join("");
}
renderChips(); renderTrend();

// ---------- seasonal ----------
const seasonCity = $("seasonCity");
DATA.cities.forEach(c => {
  const o = document.createElement("option");
  o.value = c.city_id; o.textContent = cityLabel(c);
  seasonCity.appendChild(o);
});
let seasonMetric = "temp";
function renderSeason() {
  const id = seasonCity.value;
  const rows = monthlyByCity[id] || [];
  const key = { temp: "temp_mean", precip: "precip_daily", sun: "sunshine_daily" }[seasonMetric];
  const unit = { temp: "°C", precip: "mm/天", sun: "小时/天" }[seasonMetric];
  const color = { temp: "var(--warm)", precip: "var(--cool)", sun: "var(--accent)" }[seasonMetric];
  const series = [{ name: cityLabel(cityById[id]), color, points: rows.map(r => [r.month, r[key]]) }];
  lineChart($("season"), series, { yLabel: unit, xLabel: "月份", height: 320 });
  const c = cityById[id];
  $("seasonNote").textContent = `${cityLabel(c)} · ${c.timezone} · 网格海拔 ${fmt(c.grid_elevation_m, 0)} m · 坐标吸附 ${fmt(c.coordinate_snap_km, 2)} km` + (c.notes ? ` · ${c.notes}` : "");
}
seasonCity.onchange = renderSeason;
const metricBtns = { temp: $("btnTemp"), precip: $("btnPrecip"), sun: $("btnSun") };
Object.entries(metricBtns).forEach(([k, b]) => b.onclick = () => {
  seasonMetric = k;
  Object.values(metricBtns).forEach(x => x.classList.remove("active"));
  b.classList.add("active");
  renderSeason();
});
renderSeason();

// ---------- degree days & extremes ----------
function latestYearOf(id) {
  const a = annualByCity[id] || [];
  const full = a.filter(r => r.coverage_pct >= 99);
  return (full.length ? full : a).slice(-1)[0];
}
const degItems = DATA.cities.map(c => {
  const r = latestYearOf(c.city_id);
  return r ? { label: c.name_zh, a: r.heating_degree_days, b: r.cooling_degree_days } : null;
}).filter(Boolean).sort((x, y) => (y.a || 0) - (x.a || 0)).slice(0, 14);
barChart($("degree"), degItems, {
  colorA: "var(--cool)", colorB: "var(--warm)",
  nameA: "采暖度日", nameB: "制冷度日", yLabel: "度日",
});
const extItems = DATA.cities.map(c => {
  const r = latestYearOf(c.city_id);
  return r ? { label: c.name_zh, a: r.frost_days, b: r.hot_days } : null;
}).filter(Boolean).sort((x, y) => (y.a || 0) - (x.a || 0)).slice(0, 14);
barChart($("extremes"), extItems, {
  colorA: "var(--cool)", colorB: "var(--warm)",
  nameA: "霜冻日", nameB: "高温日", yLabel: "天",
});

// ---------- qc ----------
const FLAG_TEXT = {
  DST_OFFSET_MISMATCH: "夏令时偏移偏差",
  SUNRISE_SUNSET_SENTINEL: "极昼/极夜日出日落哨兵值",
  TEMPERATURE_2M_MAX_OUT_OF_RANGE: "最高温越界",
  TEMPERATURE_2M_MIN_OUT_OF_RANGE: "最低温越界",
  TEMPERATURE_2M_MEAN_OUT_OF_RANGE: "平均温越界",
  TEMP_MAX_BELOW_MIN: "最高温低于最低温",
  TEMP_MEAN_OUTSIDE_MINMAX: "平均温落在最值之外",
  SUNSHINE_EXCEEDS_DAYLIGHT: "日照超过昼长",
  RAIN_EXCEEDS_PRECIPITATION: "降雨超过总降水",
  GUST_BELOW_WIND_SPEED: "阵风小于风速",
  PRECIP_HOURS_ZERO_WITH_RAIN: "有降水但降水小时为 0",
  WEATHER_CODE_UNKNOWN: "未知天气代码",
};
hBarChart($("qc"), Object.entries(DATA.qc.counts).map(([k, v]) => ({ label: FLAG_TEXT[k] || k, value: v })));
const dstCities = Object.entries(DATA.qc.dst_by_city);
$("qcNote").textContent =
  (dstCities.length ? `夏令时偏差影响 ${dstCities.length} 个城市（如 ${dstCities.slice(0, 4).map(([c]) => cityById[c].name_zh).join("、")}）。` : "") +
  (DATA.qc.polar.length ? ` 极地条件：${DATA.qc.polar.map(p => `${cityById[p.city_id].name_zh} ${p.condition === "polar_night" ? "极夜" : "极昼"} ${p.days} 天`).join("；")}。` : "");

// ---------- scatter ----------
const indLabels = DATA.indicators.labels;
const indNames = Object.keys(indLabels);
const indX = $("indX"), indY = $("indY"), indYear = $("indYear");
indNames.forEach(n => {
  [indX, indY].forEach(sel => {
    const o = document.createElement("option");
    o.value = n; o.textContent = `${indLabels[n].label}`;
    sel.appendChild(o);
  });
});
indX.value = indNames.includes("gdp_per_capita_usd") ? "gdp_per_capita_usd" : indNames[0];
indY.value = indNames.includes("co2_tonnes_per_capita") ? "co2_tonnes_per_capita" : indNames[1 % indNames.length];
const years = [...new Set(Object.values(DATA.indicators.values).flatMap(v => Object.keys(v)))].sort().reverse();
years.forEach(y => { const o = document.createElement("option"); o.value = y; o.textContent = y; indYear.appendChild(o); });

function renderScatter() {
  const x = indX.value, y = indY.value, yr = indYear.value;
  const pts = Object.entries(DATA.indicators.values).map(([iso, byYear]) => {
    const rec = byYear[yr] || {};
    const city = DATA.cities.find(c => c.country_iso3 === iso);
    return {
      label: iso,
      x: rec[x] ?? null,
      y: rec[y] ?? null,
      color: "var(--accent)",
    };
  });
  scatterChart($("scatter"), pts, {
    xLabel: `${indLabels[x].label} (${indLabels[x].unit})`,
    yLabel: `${indLabels[y].label} (${indLabels[y].unit})`,
  });
  const miss = DATA.indicators.missing_pct;
  $("scatterNote").textContent =
    `${yr} 年：${pts.filter(p => p.x !== null && p.y !== null).length} / ${pts.length} 个国家同时有这两个指标。` +
    `整体缺失率：${x} ${fmt(miss[x], 1)}%，${y} ${fmt(miss[y], 1)}%。`;
}
[indX, indY, indYear].forEach(e => e.onchange = renderScatter);
renderScatter();

// ---------- city table ----------
const rows = DATA.cities.map(c => `
  <tr>
    <td>${c.name_zh}</td>
    <td>${c.name}</td>
    <td>${c.country_iso3}</td>
    <td>${c.timezone}</td>
    <td class="num">${fmt(c.grid_elevation_m, 0)}</td>
    <td class="num">${fmt(c.coordinate_snap_km, 2)}</td>
    <td class="num">${c.row_count.toLocaleString()}</td>
    <td>${c.country ? (c.country.income_level || "–") : "–"}</td>
  </tr>`).join("");
$("cityTable").innerHTML = `<thead><tr>
  <th>城市</th><th>City</th><th>国家</th><th>时区</th>
  <th>网格海拔 (m)</th><th>吸附距离 (km)</th><th>观测行数</th><th>收入组</th>
</tr></thead><tbody>${rows}</tbody>`;
</script>
</body>
</html>
"""
