// Affiliate links and AdSense slot checks for the map.
// Keep the rules in step with pipeline/monetization.py (tests compare the two).
// A missing ID never becomes a tagged or invented URL.

const PLAIN_URLS = {
  watch: "https://www.ufc.com/events",
  tickets: "https://www.ticketmaster.com/search?q={query}",
  gear: "https://www.amazon.com/s?k={query}",
};
const LABELS = {
  watch: "Watch their next fight",
  tickets: "Fight tickets",
  gear: "Training gear",
};
const GEAR_QUERY = "MMA training gear";
const SLOTS = ["panel", "rankings", "about", "page"];
let current = normalize(null);

function enabled(value) {
  if (typeof value === "boolean") return value;
  return typeof value === "string" && /^(1|true|yes|on)$/i.test(value.trim());
}

function text(value) {
  if (typeof value === "string") return value.trim();
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return "";
}

function tagOf(value) {
  const out = text(value);
  return /^[A-Za-z0-9_-]{1,64}$/.test(out) ? out : "";
}

/** Percent-encode like Python urllib.parse.quote(s, safe=""). */
function enc(value) {
  return encodeURIComponent(value).replace(/[!'()*~]/g, (ch) =>
    `%${ch.charCodeAt(0).toString(16).toUpperCase()}`);
}

export function normalize(raw) {
  const src = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
  const ads = src.adsense && typeof src.adsense === "object" ? src.adsense : {};
  const slotsIn = ads.slots && typeof ads.slots === "object" ? ads.slots : {};
  const aff = src.affiliates && typeof src.affiliates === "object" ? src.affiliates : {};
  const slots = {};
  for (const name of SLOTS) slots[name] = text(slotsIn[name]);
  return {
    adsense: { enabled: enabled(ads.enabled), client: text(ads.client), slots },
    affiliates: {
      amazon_tag: tagOf(aff.amazon_tag),
      watch_url: text(aff.watch_url),
      tickets_url: text(aff.tickets_url),
      gear_url: text(aff.gear_url),
    },
  };
}

function fill(template, ctx) {
  if (template.includes("{tag}") && !ctx.tag) return null;
  let bad = false;
  const filled = template.replace(/\{(query|event|opponent|fighter|gym|tag)\}/g, (_, key) => {
    if (!Object.prototype.hasOwnProperty.call(ctx, key)) { bad = true; return ""; }
    return enc(ctx[key] ?? "");
  });
  if (bad || filled.includes("{") || filled.includes("}")) return null;
  return filled;
}

function validUrl(url) {
  if (!url || !(url.startsWith("https://") || url.startsWith("http://"))) return false;
  if (/[\s{}]/.test(url) || /[?&]tag=(&|$)/.test(url)) return false;
  try {
    const parsed = new URL(url);
    return (parsed.protocol === "https:" || parsed.protocol === "http:") && Boolean(parsed.host);
  } catch {
    return false;
  }
}

function amazonHost(url) {
  // amazon.* storefronts only. Short amzn.to links are left untouched.
  let host = "";
  try { host = new URL(url).hostname.toLowerCase(); } catch { return false; }
  return host.includes("amazon.");
}

function withAmazonTag(url, tag) {
  const already = /[?&]tag=/.test(url);
  if (!tag || !amazonHost(url) || already) return [url, Boolean(tag && amazonHost(url) && already)];
  return [`${url}${url.includes("?") ? "&" : "?"}tag=${enc(tag)}`, true];
}

/**
 * One outbound link, or null. `sponsored` is true only when the URL uses the
 * owner's affiliate URL or Amazon tag.
 * @param {string} kind "watch" | "tickets" | "gear"
 * @param {{event?: string, opponent?: string, fighter?: string, gym?: string}} ctx
 * @param {object} [config] defaults to the file loaded by loadMonetization
 */
export function linkFor(kind, ctx = {}, config = current) {
  if (!Object.prototype.hasOwnProperty.call(PLAIN_URLS, kind)) return null;
  const cfg = normalize(config);
  const aff = cfg.affiliates;
  const event = String(ctx.event ?? "").trim();
  const opponent = String(ctx.opponent ?? "").trim();
  const fighter = String(ctx.fighter ?? "").trim();
  const gym = String(ctx.gym ?? "").trim();
  // A rankings "next fight" with no opponent is a note such as an injury, not a bout.
  if ((kind === "watch" || kind === "tickets") && (!event || !opponent)) return null;
  const query = kind === "gear" ? GEAR_QUERY : [event, opponent].filter(Boolean).join(" ");
  const values = { query, event, opponent, fighter, gym, tag: aff.amazon_tag };

  let href = null;
  let sponsored = false;
  const custom = aff[`${kind}_url`];
  if (custom) {
    const filled = fill(custom, values);
    if (validUrl(filled)) { href = filled; sponsored = true; }
  }
  if (!href) {
    const filled = fill(PLAIN_URLS[kind], values);
    if (!validUrl(filled)) return null;
    href = filled;
    sponsored = false;
  }
  if (aff.amazon_tag) {
    const [tagged, did] = withAmazonTag(href, aff.amazon_tag);
    if (did && validUrl(tagged)) { href = tagged; sponsored = true; }
  }
  if (!validUrl(href)) return null;
  return { href, label: LABELS[kind], sponsored };
}

/** Numeric ad-unit ID when this placement may render, else null. */
export function slotId(name, config = current) {
  if (!SLOTS.includes(name)) return null;
  const ads = normalize(config).adsense;
  if (!ads.enabled || !/^ca-pub-\d{10,20}$/.test(ads.client)) return null;
  return /^\d{6,20}$/.test(ads.slots[name] || "") ? ads.slots[name] : null;
}

export function clientId(config = current) {
  const client = normalize(config).adsense.client;
  return /^ca-pub-\d{10,20}$/.test(client) ? client : null;
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[ch]);
}

/** A row of links. Affiliate ones are labeled and use rel="sponsored nofollow". */
export function offersHtml(links) {
  const items = (links || []).filter(Boolean).map((link) => {
    const rel = link.sponsored ? "sponsored nofollow noopener" : "noopener";
    const mark = link.sponsored ? ' <span class="aff">Affiliate</span>' : "";
    return `<a href="${esc(link.href)}" target="_blank" rel="${rel}">${esc(link.label)}</a>${mark}`;
  });
  if (!items.length) return "";
  return `<p class="offers">${items.join(' <span class="offer-sep" aria-hidden="true">·</span> ')}</p>`;
}

export async function loadMonetization() {
  try {
    const response = await fetch(new URL("../data/monetization.json", import.meta.url), { cache: "no-cache" });
    current = normalize(response.ok ? await response.json() : null);
  } catch {
    current = normalize(null);
  }
  return current;
}
