// レー探 取締スポット一覧のサービスワーカー
// ・ページの部品（HTML・CSS・JS・アイコン・Leaflet）は最初に保存し、オフラインでも開ける
// ・取締スポットのデータは、つながるときは最新を取り、つながらないときは前回の分を使う
// ・地図の画像は一度見た場所を保存して再利用する（増えすぎたら古いものから消す）
// 中身を変えたら VERSION を上げること
const VERSION = "v4";
const SHELL = `radar-shell-${VERSION}`;
const DATA = "radar-data";
const TILES = "radar-tiles";
const MAX_TILES = 2000;

const SHELL_FILES = [
  "./", "index.html", "about.html", "manifest.webmanifest",
  "assets/app.css", "assets/app.js", "assets/common.js", "assets/icon.png",
  "assets/icons/icon-192.png", "assets/icons/icon-512.png", "assets/icons/maskable-512.png",
  "assets/icons/apple-touch-icon.png",
  "data/ui/kind-signal.svg", "data/ui/kind-pedestrian.svg", "data/ui/kind-stop.svg",
  "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css",
  "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js",
];

self.addEventListener("install", (e) => {
  e.waitUntil((async () => {
    const cache = await caches.open(SHELL);
    // 1つ取れなくても全体を失敗させない
    await Promise.all(SHELL_FILES.map((u) =>
      cache.add(new Request(u, { cache: "reload", mode: u.startsWith("http") ? "cors" : "same-origin" }))
        .catch(() => {})));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    const keep = [SHELL, DATA, TILES];
    for (const k of await caches.keys()) if (!keep.includes(k)) await caches.delete(k);
    await self.clients.claim();
  })());
});

async function networkFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  try {
    const res = await fetch(req, { cache: "no-cache" });
    if (res.ok) cache.put(req, res.clone());
    return res;
  } catch (err) {
    const hit = await cache.match(req, { ignoreSearch: true });
    if (hit) return hit;
    throw err;
  }
}

async function staleWhileRevalidate(req) {
  const cache = await caches.open(SHELL);
  const hit = await cache.match(req, { ignoreSearch: true });
  const update = fetch(req).then((res) => {
    if (res.ok) cache.put(req, res.clone());
    return res;
  }).catch(() => null);
  return hit || (await update) || Response.error();
}

let trimming = false;
async function trimTiles() {
  if (trimming) return;
  trimming = true;
  try {
    const cache = await caches.open(TILES);
    const keys = await cache.keys();
    for (let i = 0; i < keys.length - MAX_TILES; i++) await cache.delete(keys[i]);
  } finally {
    trimming = false;
  }
}

async function tile(req) {
  const cache = await caches.open(TILES);
  const hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok) {
    await cache.put(req, res.clone());
    trimTiles();
  }
  return res;
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);

  if (url.hostname === "tile.openstreetmap.org") {
    e.respondWith(tile(req));
  } else if (url.origin === location.origin && url.pathname.endsWith(".json") && url.pathname.includes("/data/")) {
    e.respondWith(networkFirst(req, DATA));
  } else if (req.mode === "navigate") {
    // ページ：最新を取り、オフラインなら保存したものを出す
    e.respondWith(networkFirst(req, SHELL).catch(async () =>
      (await caches.match(url.pathname.endsWith("about.html") ? "about.html" : "./")) || Response.error()));
  } else if (url.origin === location.origin || url.hostname === "cdnjs.cloudflare.com") {
    e.respondWith(staleWhileRevalidate(req));
  }
});
