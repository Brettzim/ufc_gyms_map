// Ad spaces (Google AdSense).
//
// Google's ad script is loaded by a tag in each page's <head> (AdSense asked for it to verify the
// site). Until a slot ID is filled in, the ad spaces stay hidden, so the site looks as it does
// without ads. Add ?ads=preview to the URL to see
// where the ads will go.
//
// Once AdSense approves the site:
//   1. client: your publisher ID, "ca-pub-…" (AdSense → Account → Account information)
//   2. slots:  the ID of a display ad unit for each space (AdSense → Ads → By ad unit)
//      panel: fixed size 320×100 · about: responsive
//      Leave panel empty: it sits on the map screen, and AdSense turns sites down for ads on screens
//      without content of their own ("Google-served ads on screens without publisher-content").
//      The map page's Content-Security-Policy (index.html) also only allows the site's own scripts.
//   3. Put site/ads.txt in place (see README → Ads).
export const ADSENSE = {
  client: "ca-pub-3050085117145274",
  slots: {
    panel: "",
    about: "",
  },
};

const SCRIPT = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js";
const preview = new URLSearchParams(location.search).get("ads") === "preview";

let scriptAdded = false;
function loadScript() {
  if (scriptAdded || document.querySelector(`script[src^="${SCRIPT}"]`)) return; // already in <head>
  scriptAdded = true;
  const s = document.createElement("script");
  s.async = true;
  s.src = `${SCRIPT}?client=${encodeURIComponent(ADSENSE.client)}`;
  s.crossOrigin = "anonymous";
  document.head.appendChild(s);
}

/** Fill an ad space. Returns false (and leaves it hidden) when there is nothing to show. */
export function fillAd(box, name, { width, height } = {}) {
  const slot = ADSENSE.slots[name];
  const live = ADSENSE.client && slot;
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
  ins.dataset.adClient = ADSENSE.client;
  ins.dataset.adSlot = slot;
  if (width) {
    Object.assign(ins.style, { display: "inline-block", width: `${width}px`, height: `${height}px` });
  } else {
    ins.style.display = "block";
    ins.dataset.adFormat = "auto";
    ins.dataset.fullWidthResponsive = "true";
  }
  box.appendChild(ins);
  loadScript();
  (window.adsbygoogle = window.adsbygoogle || []).push({});
  return true;
}
