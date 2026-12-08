import { writeFile } from "node:fs/promises";

const DEBUG = "http://127.0.0.1:9222";
const BASE = "http://127.0.0.1:63725";
const DS = "e3f35f63-451a-4363-959d-fa2bfc6cd355";
const ANALYSIS = "fd6e41e0-7aa5-4f2e-a97a-dd1ce4327ddf";

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const ONLY = new Set(process.argv.slice(2));

class CDP {
  constructor(url) {
    this.ws = new WebSocket(url);
    this.id = 0;
    this.pending = new Map();
    this.ready = new Promise((resolve, reject) => {
      this.ws.onopen = resolve;
      this.ws.onerror = reject;
    });
    this.ws.onmessage = (event) => {
      const message = JSON.parse(event.data);
      if (message.id && this.pending.has(message.id)) {
        const { resolve, reject } = this.pending.get(message.id);
        this.pending.delete(message.id);
        if (message.error) reject(new Error(JSON.stringify(message.error)));
        else resolve(message.result);
      }
    };
  }
  async cmd(method, params = {}) {
    await this.ready;
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
}

async function evaluate(client, expression) {
  const result = await client.cmd("Runtime.evaluate", {
    expression,
    awaitPromise: true,
    returnByValue: true,
  });
  if (result.exceptionDetails) {
    throw new Error(result.exceptionDetails.text);
  }
  return result.result?.value;
}

const diagnostics = `(() => {
  const root = document.documentElement;
  const overflowing = [...document.querySelectorAll("body *")]
    .filter((el) => {
      const r = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      return style.overflowX === "visible" && r.width > 1 && r.right > root.clientWidth + 1;
    })
    .slice(0, 12)
    .map((el) => ({ tag: el.tagName, text: (el.textContent || "").trim().slice(0, 60), right: Math.round(el.getBoundingClientRect().right) }));
  return {
    url: location.pathname,
    title: document.title,
    viewport: [root.clientWidth, window.innerHeight],
    scrollWidth: root.scrollWidth,
    horizontalOverflow: root.scrollWidth > root.clientWidth + 1,
    overflowing,
    bodyText: (document.body.innerText || "").replace(/\\s+/g, " ").slice(0, 700),
    buttons: [...document.querySelectorAll("button")].map((b) => (b.getAttribute("aria-label") || b.textContent || "").trim()).filter(Boolean).slice(0, 40),
    selects: [...document.querySelectorAll("select")].map((s) => ({ value: s.value, options: [...s.options].map((o) => o.value) })),
  };
})()`;

async function capture({ name, path, width, height, mobile = false, actions = [], colorScheme }) {
  if (ONLY.size > 0 && !ONLY.has(name)) return;
  const target = await fetch(`${DEBUG}/json/new?${encodeURIComponent(BASE + path)}`, { method: "PUT" }).then((r) => r.json());
  const client = new CDP(target.webSocketDebuggerUrl);
  try {
    await client.cmd("Page.enable");
    await client.cmd("Runtime.enable");
    await client.cmd("Emulation.setDeviceMetricsOverride", {
      width,
      height,
      deviceScaleFactor: 1,
      mobile,
    });
    if (colorScheme) {
      await client.cmd("Emulation.setEmulatedMedia", {
        features: [{ name: "prefers-color-scheme", value: colorScheme }],
      });
    }
    await sleep(9000);
    for (const action of actions) {
      await evaluate(client, action);
      await sleep(1800);
    }
    const diag = await evaluate(client, diagnostics);
    const shot = await client.cmd("Page.captureScreenshot", { format: "png", fromSurface: true });
    await writeFile(`docs/testing/qa/${name}.png`, Buffer.from(shot.data, "base64"));
    console.log(JSON.stringify({ name, ...diag }));
  } finally {
    client.ws.close();
    await fetch(`${DEBUG}/json/close/${target.id}`).catch(() => {});
  }
}

const tab = (label) =>
  `[...document.querySelectorAll("button")].find((b) => (b.textContent || "").trim() === ${JSON.stringify(label)})?.click()`;
const selectMetric = (value) =>
  `(() => { const s = [...document.querySelectorAll("select")].find((el) => [...el.options].some((o) => o.value === ${JSON.stringify(value)})); if (!s) return "missing"; s.value = ${JSON.stringify(value)}; s.dispatchEvent(new Event("change", { bubbles: true })); return s.value; })()`;
const clickText = (text) =>
  `[...document.querySelectorAll("button")].find((b) => (b.getAttribute("aria-label") || b.textContent || "").trim() === ${JSON.stringify(text)})?.click()`;

await capture({ name: "desktop-1440-home", path: "/", width: 1440, height: 900 });
await capture({ name: "desktop-1440-home-light", path: "/", width: 1440, height: 900, colorScheme: "light" });
await capture({ name: "desktop-1440-dataset", path: `/datasets/${DS}`, width: 1440, height: 900 });
await capture({
  name: "desktop-1440-anomalies",
  path: `/datasets/${DS}`,
  width: 1440,
  height: 900,
  actions: [
    tab("Anomalies"),
    selectMetric("revenue"),
    `[...document.querySelectorAll("button")].find((b) => /detect anomalies/i.test(b.textContent || ""))?.click()`,
  ],
});
await capture({
  name: "desktop-1440-quality",
  path: `/datasets/${DS}`,
  width: 1440,
  height: 900,
  actions: [tab("Data quality")],
});
await capture({
  name: "desktop-1440-rename-modal",
  path: `/datasets/${DS}`,
  width: 1440,
  height: 900,
  actions: [clickText("Rename")],
});
await capture({ name: "desktop-1280-analysis", path: `/analysis/${ANALYSIS}`, width: 1280, height: 800 });
await capture({ name: "desktop-1440-reports", path: "/reports", width: 1440, height: 900 });
await capture({ name: "desktop-1440-dashboards", path: "/dashboard", width: 1440, height: 900 });
await capture({ name: "desktop-1440-models", path: "/models", width: 1440, height: 900 });
await capture({ name: "desktop-1440-conversations", path: "/conversations", width: 1440, height: 900 });
await capture({ name: "desktop-1440-not-found", path: `/datasets/00000000-0000-4000-8000-000000000000`, width: 1440, height: 900 });
await capture({ name: "tablet-768-dataset", path: `/datasets/${DS}`, width: 768, height: 1024, mobile: true });
await capture({ name: "mobile-390-home", path: "/", width: 390, height: 844, mobile: true });
await capture({ name: "mobile-390-dataset", path: `/datasets/${DS}`, width: 390, height: 844, mobile: true });
await capture({
  name: "mobile-390-anomalies",
  path: `/datasets/${DS}`,
  width: 390,
  height: 844,
  mobile: true,
  actions: [
    tab("Anomalies"),
    selectMetric("revenue"),
    `[...document.querySelectorAll("button")].find((b) => /detect anomalies/i.test(b.textContent || ""))?.click()`,
  ],
});
