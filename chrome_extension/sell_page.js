// Runs on the local app's pages. Tells the page the helper is installed, remembers which item
// to add when the Sell page asks (the Depop, Mercari, Vinted or Poshmark tab it opens picks it
// up), and starts a Shop refresh when the Shop page asks: the job waits in storage while the
// background script opens a Depop tab in the background, and that tab does the reading (depop.js).
document.documentElement.dataset.depopSellerExt = chrome.runtime.getManifest().version;
const SITES = ['depop', 'mercari', 'vinted', 'poshmark'];

window.addEventListener('message', (event) => {
  if (event.source !== window || !event.data) return;
  if (event.data.type === 'depop-seller:open') {
    const { batch, item, server } = event.data;
    const site = event.data.site || 'depop';      // which listing tab takes it: depop.js or marketplaces.js
    if (!SITES.includes(site)) return;
    // one job per site, so Mercari and then Vinted pressed together each fill their own tab
    const key = site === 'depop' ? 'pending' : 'pending_' + site;
    chrome.storage.local.set({ [key]: { batch, item, server, site, at: Date.now() } }, () => {
      window.postMessage({ type: 'depop-seller:stored', batch, item, site }, '*');
    });
  }
  if (event.data.type === 'depop-seller:shop-sync') {
    const { token, what, server, since } = event.data;
    chrome.storage.local.set({ shopJob: { token, what, server, since: since || null, at: Date.now() } }, () => {
      chrome.runtime.sendMessage({ type: 'open-shop-tab' });
      window.postMessage({ type: 'depop-seller:shop-started', what }, '*');
    });
  }
});
