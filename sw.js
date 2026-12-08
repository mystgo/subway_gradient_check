// 오프라인 동작용 서비스 워커.
// 앱 파일을 바꾸면 VERSION을 올려야 사용자 기기의 캐시가 새 파일로 바뀐다.
const VERSION = "v1.4.0";
const CACHE = "sgc-" + VERSION;
const SHELL = [
  "./",
  "./index.html",
  "./data/ramps.js",
  "./data/stations.js",
  "./manifest.webmanifest",
  "./icons/icon-192.png",
  "./icons/icon-512.png",
  "./icons/apple-touch-icon.png"
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("sgc-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// 같은 사이트의 GET 요청만 처리한다. 서버(API) 요청은 건드리지 않는다.
// 네트워크를 먼저 시도하되, 지하처럼 신호가 약해 3초 안에 응답이 없거나 실패하면 캐시를 쓴다.
// 늦게 도착한 네트워크 응답도 캐시에 저장해 다음 실행 때 최신 파일을 쓴다.
const TIMEOUT_MS = 3000;

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET" || new URL(req.url).origin !== self.location.origin) return;

  const network = fetch(req).then((res) => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
    return res;
  });
  e.waitUntil(network.catch(() => {}));

  const fromCache = () => caches.match(req, { ignoreSearch: true })
    .then((hit) => hit || (req.mode === "navigate" ? caches.match("./index.html") : undefined));

  e.respondWith(new Promise((resolve) => {
    let done = false;
    const finish = (res) => { if (!done && res) { done = true; resolve(res); } };
    const fallback = () => fromCache().then((hit) => {
      if (hit) finish(hit);
      else network.then(finish, () => finish(Response.error()));
    });
    const timer = setTimeout(fallback, TIMEOUT_MS);
    network.then((res) => { clearTimeout(timer); finish(res); }, () => { clearTimeout(timer); fallback(); });
  }));
});
