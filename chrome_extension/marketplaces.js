// Runs on Mercari, Vinted and Poshmark. When the local Sell page has queued an item for this site
// and this tab is on the site's "list an item" page, get the item's photos, title and description
// from the local app (through the helper's background script - this tab may not reach the app
// itself) and put them into the form. Never touches the List / Upload / Post button.

const SITES = {
  mercari: {
    name: 'Mercari',
    hosts: ['www.mercari.com', 'mercari.com'],
    isForm: (path) => path.startsWith('/sell'),
    photos: 'input[type=file][data-testid="SellPhotoInput"]',
    title: ['input[data-testid="Title"]', 'input#sellName', 'input[name*="title" i]', 'input[placeholder*="title" i]'],
    description: ['textarea[data-testid="Description"]', 'textarea#sellDescription'],
  },
  vinted: {
    name: 'Vinted',
    hosts: ['www.vinted.com', 'vinted.com'],
    isForm: (path) => path.startsWith('/items/new'),
    photos: 'input[type=file][data-testid="add-photos-input"]',
    title: ['input[data-testid="title--input"]', 'input#title', 'input[name="title"]', 'input[placeholder*="title" i]'],
    description: ['textarea[data-testid="description--input"]', 'textarea#description'],
  },
  poshmark: {
    name: 'Poshmark',
    hosts: ['poshmark.com', 'www.poshmark.com'],
    isForm: (path) => path.startsWith('/create-listing'),
    photos: 'input[type=file]#img-file-input',
    title: ['input[data-vv-name="title"]', 'input[name="title"]', 'input[placeholder*="title" i]'],
    description: ['textarea[data-vv-name="description"]'],
    note: ' Poshmark asks for the cover photo first: pick it and press Apply.',
  },
};

// Each site's own boxes come first (as seen on 2026-12-13); these are the fallbacks if a site
// renames them. Hidden boxes (a captcha's textarea, say) are never filled.
const DESCRIPTION = ['textarea[data-testid*="description" i]', 'textarea[name*="description" i]',
                     'textarea[id*="description" i]', 'textarea[placeholder*="describe" i]', 'textarea'];
const PHOTO_INPUT = 'input[type=file]';

const SITE_KEY = Object.keys(SITES).find((k) => SITES[k].hosts.includes(location.hostname));
const SITE = SITE_KEY ? SITES[SITE_KEY] : null;
let busy = false;

function banner(text, isError) {
  let b = document.getElementById('depop-seller-banner');
  if (!b) {
    b = document.createElement('div');
    b.id = 'depop-seller-banner';
    b.style.cssText = 'position:fixed;top:12px;right:12px;z-index:2147483647;background:#111;color:#fff;font:14px system-ui;padding:10px 14px;border-radius:8px;box-shadow:0 4px 16px rgba(0,0,0,.3);max-width:360px';
    document.body.appendChild(b);
  }
  b.style.background = isError ? '#b91c1c' : '#111';
  b.textContent = 'Depop Seller: ' + text;
  if (!isError) clearTimeout(b._t), b._t = setTimeout(() => b.remove(), 10000);
}

const pause = (ms) => new Promise((r) => setTimeout(r, ms));

function isVisible(el) { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; }

function firstVisible(selectors) {
  for (const sel of selectors) {
    const el = Array.from(document.querySelectorAll(sel)).find(isVisible);
    if (el) return el;
  }
  return null;
}

async function waitForVisible(selectors, ms) {
  const t0 = Date.now();
  for (;;) {
    const el = firstVisible(selectors);
    if (el || Date.now() - t0 > ms) return el;
    await pause(300);
  }
}

// Keep within the box's own limit, cutting at a word rather than mid-word.
function fit(el, text) {
  const max = el.maxLength > 0 ? el.maxLength : 0;
  if (!max || text.length <= max) return text;
  const cut = text.slice(0, max);
  const space = cut.lastIndexOf(' ');
  return (space > max * 0.6 ? cut.slice(0, space) : cut).trim();
}

// React (Mercari, Vinted) and Vue (Poshmark) both ignore a plain `el.value = x`: go through the
// native setter and fire the events they listen to.
async function setText(selectors, text, ms) {
  const el = await waitForVisible(selectors, ms);
  if (!el) return false;
  const value = fit(el, text);
  el.focus();
  const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
  el.blur();
  await pause(300);
  return el.value.trim().startsWith(value.trim().slice(0, 20));
}

function photoInput() {
  return document.querySelector(SITE.photos) || Array.from(document.querySelectorAll(PHOTO_INPUT))
    .find((i) => !i.accept || /image|jpe?g/i.test(i.accept)) || null;
}

const JOB_KEY = 'pending_' + SITE_KEY;              // sell_page.js keeps one job per site

async function pendingJob() {
  const { [JOB_KEY]: pending } = await chrome.storage.local.get(JOB_KEY);
  if (!pending || pending.site !== SITE_KEY) return null;
  if (Date.now() - pending.at > 30 * 60 * 1000) { await chrome.storage.local.remove(JOB_KEY); return null; }
  return pending;
}

function toFiles(photos) {
  const dt = new DataTransfer();
  for (const p of photos) {
    const raw = atob(p.data);
    const bytes = new Uint8Array(raw.length);
    for (let j = 0; j < raw.length; j++) bytes[j] = raw.charCodeAt(j);
    dt.items.add(new File([bytes], p.name, { type: 'image/jpeg', lastModified: Date.now() }));
  }
  return dt.files;
}

async function addPhotos(files) {
  const input = photoInput();
  if (input.multiple) {
    input.files = files;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    return;
  }
  // one photo at a time: the form re-renders after each upload, so look for the input again
  for (let i = 0; i < files.length; i++) {
    const one = new DataTransfer();
    one.items.add(files[i]);
    const target = photoInput();
    if (!target) return;
    target.files = one.files;
    target.dispatchEvent(new Event('input', { bubbles: true }));
    target.dispatchEvent(new Event('change', { bubbles: true }));
    await pause(1500);
  }
}

async function fill(job) {
  busy = true;
  try {
    banner(`fetching photos for item ${job.item}…`);
    const server = job.server || 'http://127.0.0.1:8765';
    const got = await chrome.runtime.sendMessage({ type: 'sell-photos', server, batch: job.batch, item: job.item });
    if (!got || !got.ok) throw new Error((got && got.error) || 'the helper could not get the photos from Depop Seller');
    await chrome.storage.local.remove(JOB_KEY);     // taken: a reload of this tab does not add them twice
    const { photos, title, description } = got;
    banner(`adding ${photos.length} photos to the form…`);
    await addPhotos(toFiles(photos));
    await pause(1500);                              // let the form settle after the upload
    const missed = [];
    if (title && title.trim()) {
      banner('typing the title…');
      if (!(await setText(SITE.title, title.trim(), 6000))) missed.push('title');
    } else missed.push('title (the item has none yet)');
    if (description && description.trim()) {
      banner('pasting the description…');
      if (!(await setText([...SITE.description, ...DESCRIPTION], description, 6000))) missed.push('description');
    } else missed.push('description (the item has none yet)');
    if (missed.length) {
      banner(`${photos.length} photos added for item ${job.item}, but not the ${missed.join(' or the ')} - copy it from the Sell page.${SITE.note || ''} Check everything and list it when you're ready.`, true);
    } else {
      banner(`${photos.length} photos, the title and the description added for item ${job.item}.${SITE.note || ''} Check everything, fill in the rest, and list it when you're ready.`);
    }
  } catch (e) {
    banner('failed: ' + e.message, true);
    await chrome.storage.local.remove(JOB_KEY);
  } finally {
    busy = false;
  }
}

async function tick() {
  if (busy || !SITE || !SITE.isForm(location.pathname)) return;
  const job = await pendingJob();
  if (!job) return;
  if (!photoInput()) { banner(`item ${job.item} queued - waiting for ${SITE.name}'s listing form (log in if ${SITE.name} asks)`); return; }
  await fill(job);
}

setInterval(tick, 1500);
tick();
