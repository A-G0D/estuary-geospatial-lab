"use strict";
const $ = (id) => document.getElementById(id);
const paths = {
  book: "M3 5q5-2 9 1 4-3 9-1v14q-5-2-9 1-4-3-9-1z M12 6v14",
  down: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  up: "M12 15V3M7 8l5-5 5 5M4 15v5h16v-5",
  map: "M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3z M9 3v15m6-12v15",
  tune: "M4 7h5m4 0h7M4 17h9m4 0h3M9 7a2 2 0 1 1 4 0 2 2 0 1 1-4 0M13 17a2 2 0 1 1 4 0 2 2 0 1 1-4 0",
  reset: "M4 5v6h6M4 11a8 8 0 1 1 2 7",
  box: "M8 4H4v4m0 3v2m0 3v4h4m3 0h2m3 0h4v-4m0-3v-2m0-3V4h-4m-3 0h-2",
  fit: "M9 4H4v5m0 6v5h5m6 0h5v-5m0-6V4h-5 M9 12a3 3 0 1 1 6 0 3 3 0 1 1-6 0",
  model: "M3 18l6-8 5 4 7-10M3 21h18",
};
document.querySelectorAll("[data-icon]").forEach((i) => {
  i.innerHTML =
    '<svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="' +
    paths[i.dataset.icon] +
    '"/></svg>';
});
const fmt = (n, k = 2) =>
  n == null
    ? "—"
    : Math.abs(n) >= 1e6 || (n !== 0 && Math.abs(n) < 10 ** -k)
      ? n.toExponential(2)
      : n.toLocaleString("en-US", {
          maximumFractionDigits: k,
          minimumFractionDigits: k,
        });
const pct = (x, n) => (n ? fmt((x * 100) / n, 1) + "%" : "—");
const displayDate = (d) =>
  new Date(d + "T00:00:00Z").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
let project,
  pendingFilters,
  result,
  land,
  example,
  layer = "mean",
  view = "zones",
  page = 0,
  revision = 0;
const unit = () => (project.unit ? " " + project.unit : "");
function status(msg, cls = "") {
  $("status").textContent = msg;
  $("status").className = cls;
}
async function send(path, data) {
  const body = JSON.stringify(data);
  if (new Blob([body]).size > 3000000)
    throw new Error("Use a project under 3 MB including its JSON encoding.");
  const res = await fetch("/api/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
  });
  if (!res.ok) throw new Error((await res.json()).error || "Analysis failed.");
  return res;
}
async function apply(p, importing = false) {
  const token = ++revision;
  status("Analyzing…");
  $("export").disabled = true;
  try {
    const r = await (await send("analyze", p)).json();
    if (token !== revision) return;
    result = r;
    project = p;
    page = 0;
    if (importing) {
      layer = "mean";
      view = "zones";
      $("upload").close();
      $("uploadForm").reset();
    }
    if (!r.model.grid) layer = "mean";
    render();
    status("Analysis ready", "ready");
  } catch (err) {
    if (token !== revision) return;
    if (result) render();
    if (importing && $("upload").open) {
      $("fileError").textContent = err.message;
      status("Import failed", "error");
    } else status(err.message, "error");
  } finally {
    if (token === revision) {
      pendingFilters = null;
      $("export").disabled = !project;
    }
  }
}
function filter(changes) {
  if (!project) return;
  pendingFilters = { ...(pendingFilters ?? project.filters), ...changes };
  apply({ ...project, filters: pendingFilters });
}
function render() {
  const r = result,
    s = r.summary,
    f = project.filters;
  const synthetic = project.data === example.data;
  $("title").textContent = project.title;
  $("source").textContent = synthetic ? "Synthetic example" : "Imported data";
  $("subtitle").textContent =
    (synthetic ? "Sea surface temperature" : "Observations") +
    unit() +
    "  ·  " +
    displayDate(r.start) +
    " – " +
    displayDate(r.end);
  $("count").textContent = fmt(s.count, 0);
  $("sites").textContent = r.sites.length;
  $("average").replaceChildren(fmt(s.mean), el("small", unit()));
  $("missing").replaceChildren(
    String(s.missing),
    el("small", "  " + pct(s.missing, s.count)),
  );
  for (const id of ["start", "end"]) {
    $(id).value = r[id];
    $(id).min = r.dates[0].date;
    $(id).max = r.dates.at(-1).date;
  }
  $("zone").replaceChildren(
    new Option("All zones", ""),
    ...r.zones.map((z) => new Option(z.name, z.name)),
  );
  $("zone").value = f.zone || "";
  $("zone").disabled = !r.shapes.length;
  $("zoneToggle").hidden = !r.shapes.length;
  $("clearBox").hidden = !f.bbox;
  $("days").textContent =
    r.dates.filter((d) => d.date >= r.start && d.date <= r.end && d.count)
      .length + " sampled dates";
  const bars = [],
    size = Math.ceil(r.dates.length / 42);
  for (let i = 0; i < r.dates.length; i += size) {
    const chunk = r.dates.slice(i, i + size);
    const sum = (key) => chunk.reduce((a, d) => a + d[key], 0);
    bars.push({
      start: chunk[0].date,
      end: chunk.at(-1).date,
      count: sum("count"),
      missing: sum("missing"),
    });
  }
  const max = Math.max(1, ...bars.map((d) => d.count));
  $("chart").replaceChildren(
    ...bars.map((d) => {
      const b = el(
        "button",
        null,
        d.end < r.start || d.start > r.end ? "off" : "",
      );
      b.style.height = Math.max(2, (58 * d.count) / max) + "px";
      b.style.setProperty("--missing", (58 * d.missing) / max + "px");
      b.title =
        d.start +
        (d.start === d.end ? "" : " – " + d.end) +
        " · " +
        d.count +
        " observations, " +
        d.missing +
        " missing";
      b.setAttribute("aria-label", b.title);
      b.onclick = () => filter({ start: d.start, end: d.end });
      return b;
    }),
  );
  renderTable();
  renderModel();
  setSelecting(false);
  fit();
}
function renderModel() {
  const m = result.model,
    v = $("validation");
  v.replaceChildren();
  if (m.message) {
    v.append(el("p", m.message));
    return;
  }
  v.append(el("p", "4 spatial folds · " + m.n + " sites · RMSE" + unit()));
  for (const [label, val, cls] of [
    ["Ordinary kriging", m.rmse, ""],
    ["Training mean", m.baseline, "alt"],
  ]) {
    const line = el("div", null, "line meter"),
      track = el("div", null, "track " + cls),
      bar = el("div");
    line.append(label, el("b", fmt(val)));
    bar.style.width = (100 * val) / Math.max(m.rmse, m.baseline, 1e-30) + "%";
    track.append(bar);
    v.append(line, track);
  }
  const stats = el("div", null, "diagnostics");
  for (const [title, value] of [
    ["MAE", fmt(m.mae)],
    ["95% coverage", m.coverage == null ? "—" : fmt(m.coverage * 100, 1) + "%"],
    ["Length", fmt(m.length, 1) + " km"],
  ]) {
    const div = el("div", title);
    div.append(el("strong", value));
    stats.append(div);
  }
  v.append(
    stats,
    el(
      "p",
      "Errors use held-out site means. Coverage is the share inside nominal 95% prediction intervals." +
        (m.coverage === null
          ? " Constant training values prevent evaluation of coverage."
          : ""),
    ),
  );
}
const fields = {
  zones: {
    name: "Zone",
    count: "Records",
    missing: "Missing",
    rate: "Missing %",
    mean: "Mean",
  },
  sites: {
    lon: "Longitude",
    lat: "Latitude",
    zone: "Zone",
    mean: "Mean",
    count: "Records",
    missing: "Missing",
    fold: "Fold",
    predicted: "Held-out",
    sd: "SD",
    overlap: "Overlap",
    baseline: "Baseline",
  },
  records: {
    date: "Date",
    lon: "Longitude",
    lat: "Latitude",
    zone: "Zone",
    value: "Value",
    overlap: "Overlap",
  },
};
const value = (r, k) => (k === "rate" ? pct(r.missing, r.count) : r[k]);
function renderTable() {
  const rows = result[view],
    cols = Object.keys(fields[view]),
    start = page * 7;
  for (const b of $("tabs").children)
    b.setAttribute("aria-pressed", b.dataset.view === view);
  const head = el("tr");
  for (const k of cols)
    head.append(
      el(
        "th",
        fields[view][k] +
          (["mean", "value", "sd", "predicted", "baseline"].includes(k)
            ? unit()
            : ""),
      ),
    );
  $("thead").replaceChildren(head);
  $("tbody").replaceChildren(
    ...rows.slice(start, start + 7).map((row) => {
      const tr = el("tr");
      for (const k of cols) {
        let v = value(row, k);
        if (["mean", "value", "sd", "predicted", "baseline"].includes(k))
          v = fmt(v);
        if (k === "overlap") v = v ? "Yes" : "No";
        tr.append(el("td", v ?? "—"));
      }
      return tr;
    }),
  );
  $("note").textContent =
    rows.length > 7
      ? start +
        1 +
        "–" +
        Math.min(start + 7, rows.length) +
        " of " +
        rows.length
      : !rows.length
        ? "No matching observations"
        : view === "zones"
          ? "First matching zone wins. Means exclude missing values."
          : view === "sites"
            ? "Predictions use spatial holdouts."
            : "Missing values shown as —";
  $("prev").hidden = $("next").hidden = rows.length <= 7;
  $("prev").disabled = !page;
  $("next").disabled = start + 7 >= rows.length;
}
$("next").onclick = () => {
  page++;
  renderTable();
};
$("prev").onclick = () => {
  page--;
  renderTable();
};
$("tabs").onclick = (e) => {
  if (e.target.dataset.view) {
    view = e.target.dataset.view;
    page = 0;
    renderTable();
  }
};
function download(blob, name) {
  const a = el("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
$("csv").onclick = () => {
  const cols = Object.keys(fields[view]);
  const csv = [
    cols,
    ...result[view].map((row) => cols.map((k) => value(row, k))),
  ]
    .map((row) =>
      row
        .map((v) => '"' + String(v ?? "").replaceAll('"', '""') + '"')
        .join(","),
    )
    .join("\r\n");
  download(new Blob([csv], { type: "text/csv" }), view + ".csv");
};
$("export").onclick = async () => {
  try {
    download(await (await send("export", project)).blob(), "estuary-run.zip");
  } catch (err) {
    status(err.message, "error");
  }
};
$("guide").onclick = () => $("help").showModal();
$("import").onclick = () => {
  $("fileError").textContent = "";
  $("upload").showModal();
};
document
  .querySelectorAll(".close")
  .forEach((b) => (b.onclick = () => b.closest("dialog").close()));
$("sample").onclick = () => apply(example, true);
$("uploadForm").onsubmit = async (e) => {
  e.preventDefault();
  $("fileError").textContent = "";
  try {
    const file = $("file").files[0],
      boundary = $("boundary").files[0];
    if (file.size + (boundary?.size || 0) > 3000000)
      throw new Error("Use files under 3 MB combined.");
    const read = async (file) =>
      new TextDecoder("utf-8", { fatal: true }).decode(
        await file.arrayBuffer(),
      );
    await apply(
      {
        title: $("dataset").value.trim() || "Field survey",
        unit: $("unit").value.trim(),
        data: await read(file),
        zones: boundary ? await read(boundary) : "",
        filters: {},
      },
      true,
    );
  } catch (err) {
    $("fileError").textContent = err.message;
  }
};
$("configure").onclick = () => {
  $("length").value = project.filters.length ?? "";
  $("settings").showModal();
};
$("auto").onclick = () => ($("length").value = "");
$("configureForm").onsubmit = (e) => {
  e.preventDefault();
  $("settings").close();
  filter({ length: $("length").value ? Number($("length").value) : undefined });
};
$("reset").onclick = () =>
  filter({
    start: undefined,
    end: undefined,
    zone: undefined,
    bbox: undefined,
  });
$("zone").onchange = () => filter({ zone: $("zone").value });
for (const id of ["start", "end"])
  $(id).onchange = () => filter({ [id]: $(id).value || undefined });
$("clearBox").onclick = () => filter({ bbox: undefined });

// Equirectangular display. Keep an unwrapped viewport and draw periodic copies.
const canvas = $("canvas"),
  ctx = canvas.getContext("2d");
let W,
  H,
  cx,
  cy,
  k,
  aspect,
  base,
  drag,
  selecting,
  targets = [];
const X = (x) => W / 2 + (x - cx) * k * aspect,
  Y = (y) => H / 2 - (y - cy) * k;
const lon = (u) => (u - W / 2) / (k * aspect) + cx,
  lat = (v) => (H / 2 - v) / k + cy;
const wrap = (x) => ((((x + 180) % 360) + 360) % 360) - 180;
const clamp = (v, a, b) => Math.max(a, Math.min(v, b));
function fit() {
  if (!result) return;
  W = canvas.clientWidth;
  H = canvas.clientHeight;
  const [w, s, e, n] = result.bounds;
  cx = (w + e) / 2;
  cy = (n + s) / 2;
  aspect = Math.max(0.2, Math.cos((cy * Math.PI) / 180));
  base = k = Math.min(
    (W - 72) / (Math.max(0.1, e - w) * aspect),
    (H - 74) / Math.max(0.1, n - s),
  );
  draw();
}
function copies(w, e, callback) {
  const lo = Math.ceil((lon(0) - e) / 360),
    hi = Math.floor((lon(W) - w) / 360);
  for (let i = lo; i <= hi; i++) callback(i * 360);
}
function ringPath(rings) {
  const path = new Path2D();
  for (const ring of rings) {
    path.moveTo(...ring[0]);
    for (const point of ring.slice(1)) path.lineTo(...point);
    path.closePath();
  }
  return path;
}
const colors = [
  "#34569a",
  "#247fae",
  "#179e9a",
  "#66b989",
  "#e2c35e",
  "#f2934d",
  "#d75643",
];
const uncertainty = ["#f7e5be", "#df9b96", "#ad6087", "#613b7b"];
const folds = ["#4e65ad", "#159789", "#dc9141", "#bf557a"];
function palette() {
  const m = result.model;
  const vals = (layer === "sd" || layer === "estimate" ? m.grid : result.sites)
    .map((s) => s[layer === "sd" ? "sd" : "mean"])
    .filter((x) => x != null);
  const min = Math.min(...vals),
    max = Math.max(...vals),
    c = layer === "sd" ? uncertainty : colors;
  const scale = $("scale");
  scale.replaceChildren(
    el(
      "b",
      {
        mean: "Site mean",
        estimate: "Estimate",
        sd: "Predictive SD",
        fold: "Holdout fold",
      }[layer],
    ),
  );
  function dot(color, label) {
    const d = el("span", null, "dot");
    d.style.background = color;
    scale.append(d, label);
  }
  if (layer === "fold") folds.forEach((color, i) => dot(color, String(i + 1)));
  else if (vals.length) {
    const ramp = el("div", null, "ramp");
    ramp.style.background = "linear-gradient(90deg," + c.join(",") + ")";
    if (min === max) dot(c[Math.floor(c.length / 2)], fmt(min) + unit());
    else scale.append(fmt(min), ramp, fmt(max) + unit());
  }
  if (result.sites.some((s) => s.mean == null)) dot("#879690", "Missing");
  return (v) => {
    if (v == null) return "#879690";
    if (layer === "fold") return folds[v - 1];
    const t =
      (min === max ? 0.5 : clamp((v - min) / (max - min), 0, 1)) *
      (c.length - 1);
    const i = Math.min(Math.floor(t), c.length - 2);
    return (
      "rgb(" +
      [1, 3, 5]
        .map((p) => {
          const a = parseInt(c[i].slice(p, p + 2), 16),
            b = parseInt(c[i + 1].slice(p, p + 2), 16);
          return Math.round(a + (b - a) * (t - i));
        })
        .join(",") +
      ")"
    );
  };
}
function boxPath(box, fill, stroke) {
  let [w, s, e, n] = box;
  if (e < w) e += 360;
  copies(w, e, (shift) => {
    ctx.beginPath();
    ctx.rect(X(w + shift), Y(n), (e - w) * k * aspect, (n - s) * k);
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.strokeStyle = stroke;
    ctx.stroke();
  });
}
function draw() {
  if (!result || !W) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = W * ratio;
  canvas.height = H * ratio;
  ctx.scale(ratio, ratio);
  const r = result,
    m = r.model,
    surface = layer === "sd" || layer === "estimate",
    color = palette();
  for (const b of $("layers").children) {
    b.disabled = b.dataset.layer !== "mean" && !m.grid;
    b.setAttribute("aria-pressed", b.dataset.layer === layer);
  }
  $("empty").hidden = !!r.sites.length;
  $("empty").textContent =
    "No observations in this selection. Adjust filters or reset.";
  $("tooltip").hidden = true;
  ctx.fillStyle = "#e1eef1";
  ctx.fillRect(0, 0, W, H);
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, Y(90), W, 180 * k);
  ctx.clip();
  copies(-180, 180, (shift) => {
    ctx.save();
    ctx.translate(X(shift), Y(0));
    ctx.scale(k * aspect, -k);
    ctx.fillStyle = "#f4f4e9";
    ctx.strokeStyle = "#b7c8bd";
    ctx.lineWidth = 1 / k;
    ctx.fill(land, "evenodd");
    ctx.stroke(land);
    ctx.restore();
  });
  if (surface) {
    const [w, s, e, n] = r.bounds;
    const dx = ((e - w) * k * aspect) / m.cols,
      dy = ((n - s) * k) / m.rows;
    ctx.globalAlpha = 0.78;
    copies(w, e, (shift) => {
      m.grid.forEach((p, i) => {
        ctx.fillStyle = color(layer === "sd" ? p.sd : p.mean);
        ctx.fillRect(
          X(w + shift) + (i % m.cols) * dx - (dx ? 0 : 4),
          Y(n) + (m.rows - 1 - Math.floor(i / m.cols)) * dy - (dy ? 0 : 4),
          dx ? dx + 0.45 : 8,
          dy ? dy + 0.45 : 8,
        );
      });
    });
    ctx.globalAlpha = 1;
  }
  ctx.fillStyle = "#617e83";
  ctx.font = "10px system-ui";
  ctx.strokeStyle = "#78999830";
  ctx.lineWidth = 1;
  function grid(a, b, scale, cb) {
    const step = 10 ** Math.floor(Math.log10(100 / scale));
    const d =
      [1, 2, 5, 10].map((x) => x * step).find((x) => x * scale >= 90) ||
      10 * step;
    for (let i = Math.ceil(a / d); i * d <= b; i++)
      cb(i * d, Math.max(0, -Math.floor(Math.log10(d))));
  }
  grid(lon(0), lon(W), k * aspect, (x, d) => {
    ctx.beginPath();
    ctx.moveTo(X(x), 0);
    ctx.lineTo(X(x), H);
    ctx.stroke();
    ctx.fillText(
      Math.abs(wrap(x)).toFixed(d) + "°" + (wrap(x) < 0 ? "W" : "E"),
      X(x) + 4,
      H - 8,
    );
  });
  grid(Math.max(-90, lat(H)), Math.min(90, lat(0)), k, (y, d) => {
    ctx.beginPath();
    ctx.moveTo(0, Y(y));
    ctx.lineTo(W, Y(y));
    ctx.stroke();
    ctx.fillText(
      Math.abs(y).toFixed(d) + "°" + (y < 0 ? "S" : "N"),
      5,
      Y(y) - 4,
    );
  });
  if (project.data === example.data && !surface && k * aspect > 30) {
    ctx.font = "600 11px system-ui";
    ctx.textAlign = "center";
    ctx.fillStyle = "#718578";
    for (const [name, x, y] of [
      ["S A R D I N I A", 9, 40.05],
      ["S I C I L Y", 14, 37.54],
      ["I T A L Y", 13.5, 42.35],
      ["CORSICA", 9, 42.23],
      ["S P A I N", 0.1, 41.5],
      ["T U N I S I A", 9.4, 35.7],
    ]) {
      ctx.save();
      ctx.translate(X(x), Y(y));
      if (x === 9) ctx.rotate(-1.46);
      ctx.fillText(name, 0, 0);
      ctx.restore();
    }
  }
  if ($("outlines").checked) {
    ctx.setLineDash([5, 5]);
    ctx.lineWidth = 1.3;
    for (const shape of r.shapes) {
      const ref = shape.rings[0][0][0];
      copies(ref - 180, ref + 180, (shift) => {
        ctx.beginPath();
        for (const ring of shape.rings) {
          ring.forEach(([x, y], i) =>
            ctx[i ? "lineTo" : "moveTo"](X(x + shift), Y(y)),
          );
          ctx.closePath();
        }
        ctx.strokeStyle = "#46686380";
        ctx.stroke();
        if (project.filters.zone === shape.name) {
          ctx.fillStyle = "#23a68418";
          ctx.fill("evenodd");
        }
      });
    }
    ctx.setLineDash([]);
  }
  if (project.filters.bbox)
    boxPath(project.filters.bbox, "#21967909", "#126355");
  ctx.restore();
  targets = [];
  for (const site of r.sites) {
    copies(site.lon, site.lon, (shift) => {
      const x = X(site.lon + shift),
        y = Y(site.lat);
      targets.push({ x, y, site });
      ctx.beginPath();
      ctx.arc(x, y, surface ? 3.1 : W < 510 ? 4.6 : 6.5, 0, Math.PI * 2);
      ctx.shadowColor = "#24434565";
      ctx.shadowBlur = 3;
      ctx.shadowOffsetY = 1;
      ctx.fillStyle = surface
        ? "#183a3c"
        : color(layer === "fold" ? site.fold : site.mean);
      ctx.fill();
      ctx.shadowColor = "transparent";
      ctx.strokeStyle = "white";
      ctx.lineWidth = surface ? 1.3 : 1.9;
      ctx.stroke();
    });
  }
  if (drag && selecting) {
    const a = [drag.x, drag.y, drag.u - drag.x, drag.v - drag.y];
    ctx.fillStyle = "#17867822";
    ctx.fillRect(...a);
    ctx.strokeStyle = "#10695b";
    ctx.strokeRect(...a);
  }
}
function setSelecting(on) {
  selecting = on;
  drag = null;
  canvas.classList.toggle("selecting", on);
  $("select").setAttribute("aria-pressed", on);
}
$("select").onclick = () => setSelecting(!selecting);
$("fit").onclick = fit;
$("plus").onclick = () => {
  k = Math.min(k * 1.6, base * 128);
  draw();
};
$("minus").onclick = () => {
  k = Math.max(k / 1.6, base * 0.65);
  draw();
};
$("outlines").onchange = draw;
$("layers").onclick = (e) => {
  if (e.target.dataset.layer) {
    layer = e.target.dataset.layer;
    draw();
  }
};
canvas.onpointerdown = (e) => {
  canvas.setPointerCapture(e.pointerId);
  drag = { x: e.offsetX, y: e.offsetY, u: e.offsetX, v: e.offsetY, cx, cy };
};
canvas.onpointermove = (e) => {
  if (!result) return;
  const u = e.offsetX,
    v = e.offsetY;
  if (drag) {
    drag.u = u;
    drag.v = v;
    if (!selecting) {
      cx = drag.cx + (drag.x - u) / (k * aspect);
      cy = clamp(drag.cy + (v - drag.y) / k, -90, 90);
    }
    draw();
    return;
  }
  const t = $("tooltip"),
    nearest = targets
      .map((q) => ({ ...q, d: Math.hypot(u - q.x, v - q.y) }))
      .sort((a, b) => a.d - b.d)[0];
  let tip = "";
  if (nearest && nearest.d <= 10) {
    const s = nearest.site;
    tip =
      s.zone +
      " · " +
      fmt(s.lon, 4) +
      ", " +
      fmt(s.lat, 4) +
      "\nMean " +
      fmt(s.mean) +
      unit() +
      " · " +
      s.count +
      " rows · " +
      s.missing +
      " missing";
    if (s.fold)
      tip += "\nFold " + s.fold + " · held-out " + fmt(s.predicted) + unit();
  } else if (layer === "estimate" || layer === "sd") {
    const [w, s, e, n] = result.bounds,
      m = result.model;
    const x = lon(u) + 360 * Math.round(((w + e) / 2 - lon(u)) / 360),
      y = lat(v);
    const i = m.cols === 1 ? 0 : Math.floor(((x - w) / (e - w)) * m.cols),
      j = m.rows === 1 ? 0 : Math.floor(((y - s) / (n - s)) * m.rows);
    if (
      i >= 0 &&
      i < m.cols &&
      j >= 0 &&
      j < m.rows &&
      (m.cols > 1 || Math.abs(x - w) * k * aspect <= 4) &&
      (m.rows > 1 || Math.abs(y - s) * k <= 4)
    ) {
      const p = m.grid[j * m.cols + i];
      tip =
        "Estimate " +
        fmt(p.mean) +
        unit() +
        "\nPredictive SD " +
        fmt(p.sd) +
        unit();
    }
  }
  t.hidden = !tip;
  t.textContent = tip;
  if (tip) {
    t.style.left = clamp(u + 15, 5, W - t.offsetWidth - 5) + "px";
    t.style.top =
      clamp(v - t.offsetHeight - 12, 5, H - t.offsetHeight - 5) + "px";
  }
};
canvas.onpointerleave = () => ($("tooltip").hidden = true);
canvas.onpointercancel = () => {
  drag = null;
  draw();
};
canvas.onpointerup = (e) => {
  if (!drag) return;
  const { x, y } = drag,
    u = e.offsetX,
    v = e.offsetY;
  drag = null;
  if (selecting && Math.abs(u - x) > 4 && Math.abs(v - y) > 4) {
    const w = lon(Math.min(u, x)),
      east = lon(Math.max(u, x));
    const [left, right] = east - w >= 360 ? [-180, 180] : [wrap(w), wrap(east)];
    setSelecting(false);
    filter({
      bbox: [
        left,
        clamp(lat(Math.max(v, y)), -90, 90),
        right,
        clamp(lat(Math.min(v, y)), -90, 90),
      ],
    });
  }
  draw();
};
new ResizeObserver(fit).observe(canvas);
async function init() {
  try {
    const [p, rings] = await Promise.all(
      ["/api/example", "/land.json"].map(async (url) =>
        (await fetch(url)).json(),
      ),
    );
    example = p;
    land = new Path2D();
    for (const polygon of rings) land.addPath(ringPath(polygon));
    await apply(example);
  } catch (err) {
    status("Unable to open workspace. Reload the page.", "error");
  }
}
init();
