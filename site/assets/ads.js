// Explicit AdSense units for content pages. Slot IDs live in site/data/monetization.json.
// The map does not load this file: AdSense turned the site down for ads on that screen,
// and the map's Content-Security-Policy only allows the site's own scripts.
// Until adsense.enabled is true and the slot has a numeric ID, the space stays empty.
// Add ?ads=preview to the About page to see the reserved space.

import { clientId, loadMonetization, slotId } from "./monetization.js";

const SCRIPT = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js";
const preview = new URLSearchParams(location.search).get("ads") === "preview";

export { loadMonetization };

let scriptAdded = false;
function loadScript(client) {
  if (scriptAdded || document.querySelector(`script[src^="${SCRIPT}"]`)) return;
  scriptAdded = true;
  const s = document.createElement("script");
  s.async = true;
  s.src = `${SCRIPT}?client=${encodeURIComponent(client)}`;
  s.crossOrigin = "anonymous";
  document.head.appendChild(s);
}

/** Fill an ad space. Returns false (and leaves it hidden) when there is nothing to show. */
export function fillAd(box, name, { width, height } = {}) {
  const client = clientId();
  const slot = slotId(name);
  const live = Boolean(client && slot);
  if (!live && !preview) return false;
  box.hidden = false;
  box.classList.add("ad");
  const label = document.createElement("span");
  label.className = "ad-label";
  label.textContent = "Advertisement";
  box.replaceChildren(label);
  if (!live) {
    const ph = document.createElement("div");
    ph.className = "ad-placeholder";
    ph.textContent = width ? `Ad space · ${width}×${height}` : "Ad space · responsive";
    if (width) Object.assign(ph.style, { width: `${width}px`, height: `${height}px` });
    box.appendChild(ph);
    return true;
  }
  const ins = document.createElement("ins");
  ins.className = "adsbygoogle";
  ins.dataset.adClient = client;
  ins.dataset.adSlot = slot;
  if (width) {
    Object.assign(ins.style, { display: "inline-block", width: `${width}px`, height: `${height}px` });
  } else {
    ins.style.display = "block";
    ins.dataset.adFormat = "auto";
    ins.dataset.fullWidthResponsive = "true";
  }
  box.appendChild(ins);
  loadScript(client);
  (window.adsbygoogle = window.adsbygoogle || []).push({});
  return true;
}
