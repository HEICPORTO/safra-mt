// Service worker do Safra Brasil: abre rápido e mostra a última versão mesmo sem internet.
const V = "safra-v1";
const CASCA = ["./", "index.html", "cadastro.js", "manifest.webmanifest", "logo.svg", "icon-192.png", "icon-512.png", "data/malha.json"];
self.addEventListener("install", e => { e.waitUntil(caches.open(V).then(c => c.addAll(CASCA)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET") return;
  const proprio = u.origin === self.location.origin;
  const biblioteca = u.hostname === "cdn.jsdelivr.net" || u.hostname === "fonts.googleapis.com" || u.hostname === "fonts.gstatic.com";
  if (!proprio && !biblioteca) return;          // Firestore e login vão direto para a rede
  e.respondWith(caches.open(V).then(async c => {
    const antigo = await c.match(r);
    const rede = fetch(r).then(res => { if (res.ok) c.put(r, res.clone()); return res; }).catch(() => antigo);
    return antigo || rede;
  }));
});
