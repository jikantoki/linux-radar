// レー探 取締スポット一覧：地図（Leaflet）と一覧
(function () {
  "use strict";

  const KINDS = {
    fixed: "固定オービス", tracking: "追尾式取締", photo: "光電管速度取締", spot: "速度取締スポット",
    signal: "信号無視取締", pedestrian: "歩行者妨害取締", stop: "一時停止取締", restriction: "通行禁止取締",
    other: "その他",
  };
  const RULE_KINDS = ["signal", "pedestrian", "stop", "restriction"];
  const ICON_KINDS = ["signal", "pedestrian", "stop"];          // 絵で表す種類（data/ui/kind-*.svg）
  const RULE_CHAR = { restriction: "禁" };
  const SOURCES = { osm: "OpenStreetMap", preset: "独自調査" };
  const DIRS = ["北", "北東", "東", "南東", "南", "南西", "西", "北西"];
  const JAPAN = [[24.0, 122.9], [45.6, 146.0]];

  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const isRule = (k) => RULE_KINDS.includes(k);

  // ------------------------------------------------------------ 地図
  const map = L.map("map", { zoomControl: true, preferCanvas: false }).fitBounds(JAPAN);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    crossOrigin: true,  // オフライン用に保存できるよう CORS で取る
    attribution: '地図 © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>',
  }).addTo(map);
  map.attributionControl.setPrefix(false);

  // 現在地ボタン
  const Locate = L.Control.extend({
    options: { position: "topleft" },
    onAdd() {
      const div = L.DomUtil.create("div", "leaflet-bar");
      const a = L.DomUtil.create("a", "locate-btn", div);
      a.href = "#"; a.title = "現在地"; a.setAttribute("role", "button"); a.textContent = "◎";
      L.DomEvent.on(a, "click", (e) => { L.DomEvent.preventDefault(e); map.locate({ setView: true, maxZoom: 15 }); });
      L.DomEvent.disableClickPropagation(div);
      return div;
    },
  });
  new Locate().addTo(map);
  let me = null;
  map.on("locationfound", (e) => {
    if (me) me.remove();
    me = L.circleMarker(e.latlng, { radius: 9, color: "#fff", weight: 3, fillColor: "#2f8cff", fillOpacity: 1 }).addTo(map);
  });
  map.on("locationerror", () => alert("現在地を取得できませんでした。"));

  // ------------------------------------------------------------ マーカー
  function markerHtml(c, small) {
    const cls = ["mk", c.source === "preset" ? "preset" : "", isRule(c.kind) ? "rule" : "",
                 c.enabled === false ? "off" : "", small ? "small" : ""].join(" ");
    let inner = "";
    if (!small) {
      if (ICON_KINDS.includes(c.kind)) {
        return `<div class="mk-wrap"><div class="mk-img ${c.source === "preset" ? "preset" : ""} ${c.enabled === false ? "off" : ""}">`
          + `<img src="data/ui/kind-${c.kind}.svg" alt="" width="34" height="34"></div></div>`;
      }
      inner = RULE_CHAR[c.kind] || (c.limit ? String(c.limit) : "");
    }
    const color = c.enabled === false ? "#7b848c" : (c.source === "preset" ? "var(--preset)" : "var(--osm)");
    const arrow = (!small && c.direction != null)
      ? `<div class="mk-arrow" style="transform:rotate(${c.direction}deg);--c:${color}"></div>` : "";
    return `<div class="mk-wrap">${arrow}<div class="${cls}">${esc(inner)}</div></div>`;
  }

  function dirText(c) {
    if (c.direction != null) return `${DIRS[Math.floor(((c.direction + 22.5) % 360) / 45)]}向きの車（${Math.round(c.direction)}°）`;
    if (c.axis != null) return "道路沿い（上下とも）";
    return "指定なし";
  }

  function popupHtml(c) {
    const rows = [["種類", `<span class="kind ${isRule(c.kind) ? "rule" : ""}">${esc(KINDS[c.kind] || "その他")}</span>`]];
    if (!isRule(c.kind)) rows.push(["制限速度", c.limit ? `${c.limit} km/h` : "不明"]);
    rows.push(["取り締まる向き", dirText(c)]);
    if (c.memo) rows.push(["メモ", esc(c.memo)]);
    rows.push(["出典", SOURCES[c.source] || ""]);
    const links = [`<a href="https://www.google.com/maps?q=${c.lat},${c.lon}" target="_blank" rel="noopener">Google マップ</a>`];
    if (c.osm_id) links.push(`<a href="https://www.openstreetmap.org/node/${c.osm_id}" target="_blank" rel="noopener">OSM で見る</a>`);
    links.push(`<a href="#spot=${encodeURIComponent(c.id)}">この場所のリンク</a>`);
    return `<div class="pop"><h3>${esc(c.name || "（名前なし）")}</h3><table>`
      + rows.map(([k, v]) => `<tr><th>${k}</th><td>${v}</td></tr>`).join("")
      + `</table><div class="muted">${c.lat.toFixed(6)}, ${c.lon.toFixed(6)}</div>`
      + `<div class="links">${links.join("")}</div></div>`;
  }

  // ------------------------------------------------------------ データ
  let spots = [];
  const markers = new Map();
  const layer = L.layerGroup().addTo(map);
  const state = { q: "", kinds: new Set(Object.keys(KINDS)), sources: new Set(["osm", "preset"]) };

  async function load() {
    const get = (u) => fetch(u, { cache: "no-cache" }).then((r) => (r.ok ? r.json() : { cameras: [] })).catch(() => ({ cameras: [] }));
    const [osm, preset] = await Promise.all([get("data/osm-cameras.json"), get("data/preset-cameras.json")]);
    const fromOsm = (osm.cameras || []).map((c) => ({ ...c, id: `osm-${c.osm_id}`, source: "osm" }));
    const fromPreset = (preset.cameras || []).map((c) => ({ ...c, source: "preset" }));
    spots = [...fromPreset, ...fromOsm].filter((c) => typeof c.lat === "number" && typeof c.lon === "number");
    spots.forEach((c) => { if (!KINDS[c.kind]) c.kind = "other"; });
    window.__radar = { osmTimestamp: osm.osm_timestamp, presetUpdated: preset.updated_at };
    buildFilters();
    render();
    openFromHash();
  }

  function buildFilters() {
    const count = (pred) => spots.filter(pred).length;
    const chip = (attr, key, label, n, mark) =>
      `<button type="button" class="chip" data-${attr}="${key}" aria-pressed="true">${mark || ""}${esc(label)} <span class="n">${n}</span></button>`;
    const speed = Object.keys(KINDS).filter((k) => !isRule(k) && count((c) => c.kind === k));
    const rule = RULE_KINDS.filter((k) => count((c) => c.kind === k));
    $("#filters").innerHTML =
      `<div class="group">速度の取締り</div>`
      + speed.map((k) => chip("kind", k, KINDS[k], count((c) => c.kind === k), '<span class="mk"></span>')).join("")
      + (rule.length ? `<div class="group">速度に関係ない取締り</div>`
        + rule.map((k) => chip("kind", k, KINDS[k], count((c) => c.kind === k), '<span class="mk sq"></span>')).join("") : "")
      + `<div class="group">出典</div>`
      + Object.entries(SOURCES).map(([k, t]) => chip("source", k, t, count((c) => c.source === k))).join("");
    $("#filters").querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => {
      const on = b.getAttribute("aria-pressed") !== "true";
      b.setAttribute("aria-pressed", String(on));
      const [set, key] = b.dataset.kind ? [state.kinds, b.dataset.kind] : [state.sources, b.dataset.source];
      on ? set.add(key) : set.delete(key);
      render();
    }));
  }

  function visible() {
    const q = state.q.trim().toLowerCase();
    return spots.filter((c) => state.kinds.has(c.kind) && state.sources.has(c.source)
      && (!q || (c.name || "").toLowerCase().includes(q) || (c.memo || "").toLowerCase().includes(q)));
  }

  let activeId = null;
  function render() {
    const list = visible();
    const small = map.getZoom() < 9;
    layer.clearLayers();
    markers.clear();
    list.forEach((c) => {
      const icon = L.divIcon({ className: "", html: markerHtml(c, small), iconSize: [0, 0] });
      const m = L.marker([c.lat, c.lon], { icon, title: c.name || "", riseOnHover: true })
        .bindPopup(() => popupHtml(c), { maxWidth: 320 });
      m.on("popupopen", () => setActive(c.id, false));
      m.addTo(layer);
      markers.set(c.id, m);
    });
    const ts = window.__radar && window.__radar.osmTimestamp;
    $("#count").textContent = `${list.length} 件を表示（全 ${spots.length} 件）` + (ts ? `　OSM ${ts.slice(0, 10)} 時点` : "");
    document.querySelectorAll("[data-dl]").forEach((b) => { b.disabled = !list.length; });
    $("#list").innerHTML = list.length ? list.map((c) => {
      const badgeCls = ["badge", c.source === "preset" ? "preset" : "", isRule(c.kind) ? "rule" : ""].join(" ");
      const badge = ICON_KINDS.includes(c.kind)
        ? `<img class="badge-img" src="data/ui/kind-${c.kind}.svg" alt="" width="28" height="28">`
        : `<span class="${badgeCls}">${esc(RULE_CHAR[c.kind] || c.limit || "")}</span>`;
      const sub = [KINDS[c.kind], isRule(c.kind) ? "" : (c.limit ? `制限 ${c.limit}km/h` : ""), SOURCES[c.source]]
        .filter(Boolean).join("・");
      return `<li tabindex="0" data-id="${esc(c.id)}" class="${c.id === activeId ? "active" : ""}">`
        + `<span class="lead">${badge}</span><div><div class="t">${esc(c.name || "（名前なし）")}</div>`
        + `<div class="s">${esc(sub)}</div></div></li>`;
    }).join("") : `<li class="empty">条件に合う取締スポットがありません</li>`;
  }

  function setActive(id, scroll) {
    activeId = id;
    document.querySelectorAll("#list li").forEach((li) => li.classList.toggle("active", li.dataset.id === id));
    const side = $("#side");
    if (scroll && side.getBoundingClientRect().top < window.innerHeight - 40) {  // 一覧が見えているときだけ
      const li = document.querySelector(`#list li[data-id="${CSS.escape(id)}"]`);
      if (li) li.scrollIntoView({ block: "nearest" });
    }
  }

  function focusSpot(id) {
    const c = spots.find((s) => s.id === id);
    if (!c) return;
    if (!markers.has(id)) {  // 絞り込みで隠れていたら、条件を戻して表示する
      state.q = ""; $("#q").value = "";
      state.kinds.add(c.kind); state.sources.add(c.source);
      document.querySelectorAll(".chip").forEach((b) => b.setAttribute("aria-pressed",
        String(b.dataset.kind ? state.kinds.has(b.dataset.kind) : state.sources.has(b.dataset.source))));
      render();
    }
    map.flyTo([c.lat, c.lon], Math.max(map.getZoom(), 16), { duration: 0.8 });
    map.once("moveend", () => { const m = markers.get(id); if (m) m.openPopup(); });
    setActive(id, true);
    document.body.classList.remove("list-open");
    $("#side").classList.remove("open");
  }

  function openFromHash() {
    const m = location.hash.match(/^#spot=(.+)$/);
    if (m) return focusSpot(decodeURIComponent(m[1]));
    // #map=ズーム/緯度/経度 でその範囲を表示（OpenStreetMap と同じ書き方）
    const v = location.hash.match(/^#map=(\d+(?:\.\d+)?)\/(-?\d+(?:\.\d+)?)\/(-?\d+(?:\.\d+)?)$/);
    if (v) map.setView([+v[2], +v[3]], +v[1]);
  }

  // ------------------------------------------------------------ ダウンロード
  // アプリ「レー探」の「オービス」→「インポート」でそのまま読み込める形式で書き出す
  const ATTRIBUTION = "出典が osm のデータは © OpenStreetMap contributors（ODbL 1.0 https://www.openstreetmap.org/copyright）";
  const today = () => new Date().toISOString().slice(0, 10).replace(/-/g, "");

  function saveFile(name, text, type) {
    const url = URL.createObjectURL(new Blob([text], { type }));
    const a = document.createElement("a");
    a.href = url; a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function toCsv(list) {
    const cell = (v) => {
      const s = v == null ? "" : String(v);
      return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const head = ["名前", "緯度", "経度", "種類", "向き", "制限速度", "メモ", "出典", "osm_id"];
    const rows = list.map((c) => [c.name || "", c.lat, c.lon, KINDS[c.kind] || "その他",
      c.direction == null ? "" : c.direction, c.limit || "", c.memo || "", c.source, c.osm_id || ""]);
    const lines = [head, ...rows].map((r) => r.map(cell).join(","));
    if (list.some((c) => c.source === "osm")) lines.push("", "# " + ATTRIBUTION);  // 読み込むときは # の行を飛ばす
    return "\ufeff" + lines.join("\r\n") + "\r\n";   // Excel で文字化けしないよう BOM を付ける
  }

  function toJson(list) {
    const keys = ["id", "name", "lat", "lon", "kind", "direction", "axis", "limit", "memo", "source", "osm_id"];
    return JSON.stringify({
      format: "linux-radar-cameras",
      version: 1,
      exported_at: new Date().toISOString(),
      license_note: ATTRIBUTION,
      osm_timestamp: (window.__radar && window.__radar.osmTimestamp) || null,
      cameras: list.map((c) => Object.fromEntries(keys.map((k) => [k, c[k] ?? null]))),
    }, null, 1) + "\n";
  }

  document.querySelectorAll("[data-dl]").forEach((b) => b.addEventListener("click", () => {
    const list = visible();
    if (!list.length) return;
    const all = list.length === spots.length ? "all" : "filtered";
    if (b.dataset.dl === "csv") saveFile(`radar-spots-${all}-${today()}.csv`, toCsv(list), "text/csv;charset=utf-8");
    else saveFile(`radar-spots-${all}-${today()}.json`, toJson(list), "application/json");
  }));

  // ------------------------------------------------------------ 操作
  $("#q").addEventListener("input", (e) => { state.q = e.target.value; render(); });
  $("#list").addEventListener("click", (e) => { const li = e.target.closest("li[data-id]"); if (li) focusSpot(li.dataset.id); });
  $("#list").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { const li = e.target.closest("li[data-id]"); if (li) focusSpot(li.dataset.id); }
  });
  $("#list-toggle").addEventListener("click", () => {
    const open = !$("#side").classList.contains("open");
    $("#side").classList.toggle("open", open);
    document.body.classList.toggle("list-open", open);
    $("#list-toggle").textContent = open ? "地図" : "一覧";
  });
  window.addEventListener("hashchange", openFromHash);
  // ズームで小さい点⇔詳しいマーカーを切り替える
  let wasSmall = null;
  map.on("zoomend", () => { const s = map.getZoom() < 9; if (s !== wasSmall) { wasSmall = s; render(); } });
  wasSmall = map.getZoom() < 9;

  load();
})();
