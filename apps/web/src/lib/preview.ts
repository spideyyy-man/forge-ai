export interface PreviewPage {
  path: string;
  html: string;
  /** The same page as one ordinary file to keep: styles and scripts inside, none of the preview's own code. */
  file: string;
  /** Things the page asked for that the preview does not load. */
  skipped: string[];
  /** The page is source code that only a dev server or a build can turn into something viewable. */
  needsBuild: boolean;
}

/** Returns the file's text, or null when it does not exist. */
export type ReadFile = (relativePath: string) => Promise<string | null>;

const ENTRIES = ["index.html", "public/index.html", "src/index.html", "dist/index.html", "build/index.html"];
const REMOTE = /^(?:[a-z][a-z\d+.-]*:|\/\/)/i;

// The page runs with no origin: it cannot reach Forge, your session, or the network.
const POLICY =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; form-action 'none'";

// Browsers refuse storage to a page without an origin, so give it one that lasts until reload.
// Errors and clicked links are reported to the preview window.
const BRIDGE = `(() => {
  const store = () => { const m = new Map(); return {
    getItem: (k) => m.has(String(k)) ? m.get(String(k)) : null, setItem: (k, v) => { m.set(String(k), String(v)); },
    removeItem: (k) => { m.delete(String(k)); }, clear: () => m.clear(), key: (i) => [...m.keys()][i] ?? null,
    get length() { return m.size; } }; };
  for (const name of ["localStorage", "sessionStorage"]) Object.defineProperty(window, name, { value: store() });
  const tell = (forgePreview) => parent.postMessage({ forgePreview }, "*");
  addEventListener("error", (e) => { if (e.message) tell({ error: e.message }); });
  addEventListener("unhandledrejection", (e) => tell({ error: String(e.reason) }));
  // Pointing: the next click names an element instead of pressing it.
  let picking = false, marked = null;
  const mark = (el) => { if (marked) marked.style.outline = marked.dataset.forgeOutline || ""; if (marked) delete marked.dataset.forgeOutline;
    marked = el; if (el) { el.dataset.forgeOutline = el.style.outline; el.style.outline = "3px solid #ffc83d"; } };
  addEventListener("message", (e) => { if (e.source !== parent) return; picking = Boolean(e.data && e.data.forgePick); mark(null); });
  addEventListener("mouseover", (e) => { if (picking && e.target.style) mark(e.target); }, true);
  addEventListener("click", (e) => {
    if (!picking) return;
    e.preventDefault(); e.stopImmediatePropagation();
    const el = e.target; mark(null); picking = false;
    tell({ pick: { tag: el.tagName.toLowerCase(), id: el.id, text: (el.innerText || el.getAttribute("aria-label") || el.getAttribute("alt") || "").trim().slice(0, 80) } });
  }, true);
  addEventListener("click", (e) => {
    const link = !e.defaultPrevented && e.target.closest && e.target.closest("a[href]");
    if (!link) return;
    e.preventDefault();
    const href = link.getAttribute("href");
    if (href.startsWith("#")) document.getElementById(href.slice(1))?.scrollIntoView();
    else tell({ open: href });
  });
})()`;

/** Resolve a page's link to a path inside the project; null when it is remote or leaves the project. */
export function resolveInProject(fromFile: string, ref: string): string | null {
  const clean = ref.split(/[?#]/)[0].trim();
  if (!clean || REMOTE.test(clean)) return null;
  const folder = fromFile.split("/").slice(0, -1);
  // "/x" means the site root. shortcut: that is the page's own folder, fine until nested pages use it.
  const parts = [...folder];
  for (const part of clean.replace(/^\/+/, "").split("/")) {
    if (part === "..") {
      if (!parts.length) return null;
      parts.pop();
    } else if (part && part !== ".") parts.push(part);
  }
  return parts.join("/");
}

async function loadPage(path: string, source: string, read: ReadFile): Promise<PreviewPage> {
  const doc = new DOMParser().parseFromString(source, "text/html");
  const skipped = new Set<string>();
  let needsBuild = false;

  const fetchLocal = async (ref: string) => {
    const target = resolveInProject(path, ref);
    const text = target ? await read(target) : null;
    if (text === null) skipped.add(ref);
    return text;
  };

  for (const link of doc.querySelectorAll<HTMLLinkElement>('link[rel~="stylesheet"][href]')) {
    const css = await fetchLocal(link.getAttribute("href")!);
    if (css === null) continue;
    const style = doc.createElement("style");
    style.textContent = css.replace(/<\/style/gi, "<\\/style");
    link.replaceWith(style);
  }
  for (const script of doc.querySelectorAll<HTMLScriptElement>("script[src]")) {
    const src = script.getAttribute("src")!;
    if (/\.(tsx?|jsx|vue|svelte)$/i.test(src.split(/[?#]/)[0])) {
      needsBuild = true;
      continue;
    }
    const code = await fetchLocal(src);
    if (code === null) continue;
    const isModule = script.type === "module";
    if (isModule && /\bimport\b[^;]*["'][./]/.test(code)) needsBuild = true;
    const late = !isModule && (script.defer || script.async);
    script.removeAttribute("src");
    script.textContent = code.replace(/<\/script/gi, "<\\/script");
    if (late) doc.body.append(script); // inline scripts ignore "defer"
  }
  for (const image of doc.querySelectorAll<HTMLImageElement>("img[src]")) {
    const src = image.getAttribute("src")!;
    if (src.startsWith("data:")) continue;
    const svg = /\.svg$/i.test(src.split(/[?#]/)[0]) ? await fetchLocal(src) : null;
    if (svg === null) skipped.add(src);
    else image.setAttribute("src", `data:image/svg+xml,${encodeURIComponent(svg)}`);
  }

  const file = `<!doctype html>\n${doc.documentElement.outerHTML}`;
  const bridge = doc.createElement("script");
  bridge.textContent = BRIDGE;
  const policy = doc.createElement("meta");
  policy.httpEquiv = "Content-Security-Policy";
  policy.content = POLICY;
  doc.head.prepend(policy, bridge);
  return { path, html: `<!doctype html>${doc.documentElement.outerHTML}`, file, skipped: [...skipped], needsBuild };
}

/** Build a self-contained page from project files, or null when there is no web page yet. */
export async function buildPreview(read: ReadFile, wanted?: string): Promise<PreviewPage | null> {
  let unbuilt: PreviewPage | null = null;
  for (const path of wanted ? [wanted, ...ENTRIES] : ENTRIES) {
    const source = await read(path);
    if (source === null) continue;
    const page = await loadPage(path, source, read);
    if (!page.needsBuild) return page;
    unbuilt ??= page;
  }
  return unbuilt;
}

const NAMES: Record<string, string> = { a: "link", button: "button", img: "picture", svg: "picture", input: "field", textarea: "field", select: "menu", p: "text", li: "list item", nav: "menu bar", body: "page" };

/** Turn what the page said was clicked into words. The page is untrusted, so this is only ever text in a draft. */
export function describePick(pick: { tag?: unknown; id?: unknown; text?: unknown }): string {
  const clean = (value: unknown, max: number) => String(value ?? "").replace(/[`"\s]+/g, " ").trim().slice(0, max);
  const tag = clean(pick.tag, 20);
  const text = clean(pick.text, 80);
  const id = clean(pick.id, 40);
  const name = /^h[1-6]$/.test(tag) ? "heading" : NAMES[tag] ?? "part";
  return `the ${name}${text ? ` "${text}"` : ""} (<${tag || "element"}${id ? ` id=${id}` : ""}>)`;
}
