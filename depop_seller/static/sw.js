// Depop Seller's service worker. It steps in only when a page of the app cannot be reached at all:
// the installed app's own icon (the one Chrome makes) only opens a window and cannot start the app,
// so instead of Chrome's "This site can't be reached" the seller is told how to open it. It caches
// nothing and passes every request straight through, so the pages are always the ones on disk.
const OFFLINE = '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Depop Seller</title>'
  + '<meta name="viewport" content="width=device-width"></head>'
  + '<body style="margin:0;font:16px/1.5 system-ui,sans-serif;color:#3f3f46;background:#fafafa">'
  + '<div style="max-width:520px;margin:80px auto;padding:0 24px;text-align:center">'
  + '<h1 style="font-size:22px;color:#18181b">Depop Seller is not open</h1>'
  + '<p>This window cannot start it by itself. Close this window, then open Depop Seller with the '
  + 'icon you always use to start it - in the Dock, Applications or on your desktop.</p>'
  + '</div></body></html>';

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (event) => {
  if (event.request.mode !== 'navigate') return;        // everything but opening a page: untouched
  event.respondWith(fetch(event.request).catch(() =>
    new Response(OFFLINE, { headers: { 'Content-Type': 'text/html; charset=utf-8' } })));
});
