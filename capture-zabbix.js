// Captures du frontend Zabbix (http://127.0.0.1:8080, redirige vers adm) dans un Chrome headless
// a profil vierge : rien d'autre que la page Zabbix ne peut apparaitre.
// Usage : node --experimental-websocket capture-zabbix.js plan.json
//   plan.json = [{"nom":"01-latest-data","url":"zabbix.php?...","attente":4,"hauteur":800}, ...]
// Mot de passe Admin du lab lu dans la variable d'environnement ZBX_PW.
const { spawn } = require("child_process");
const fs = require("fs"), path = require("path"), os = require("os");
const BASE = "http://127.0.0.1:8080/";
const OUT = path.join(__dirname, "..", "rendu", "captures");
const plan = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const chrome = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const prof = fs.mkdtempSync(path.join(os.tmpdir(), "zbx-chrome-"));
const port = 9333;
const proc = spawn(chrome, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`,
  "--no-first-run", "--disable-extensions", "--window-size=1400,820", "--hide-scrollbars", "about:blank"]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  let ws;
  for (let i = 0; i < 40 && !ws; i++) {
    try {
      const l = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
      const p = l.find((t) => t.type === "page");
      if (p) ws = new WebSocket(p.webSocketDebuggerUrl);
    } catch (e) { await sleep(250); }
  }
  await new Promise((r) => (ws.onopen = r));
  let id = 0; const wait = {};
  ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && wait[d.id]) { wait[d.id](d); delete wait[d.id]; } };
  const cmd = (method, params = {}) => new Promise((r) => { const i = ++id; wait[i] = r; ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async (expr) => (await cmd("Runtime.evaluate", { expression: expr, returnByValue: true })).result?.result?.value;
  await cmd("Page.enable");
  // Connexion
  await cmd("Page.navigate", { url: BASE + "index.php" }); await sleep(2500);
  await ev(`document.querySelector('#name').value='Admin';document.querySelector('#password').value=${JSON.stringify(process.env.ZBX_PW)};document.querySelector('#enter').click();`);
  await sleep(3000);
  console.log("connecte :", await ev("location.href"));
  for (const s of plan) {
    const h = s.hauteur || 820;
    await cmd("Emulation.setDeviceMetricsOverride", { width: s.largeur || 1400, height: h, deviceScaleFactor: 1, mobile: false });
    await cmd("Page.navigate", { url: BASE + s.url }); await sleep((s.attente || 4) * 1000);
    if (s.js) await ev(s.js), await sleep(1000);
    const r = await cmd("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(path.join(OUT, s.nom + ".png"), Buffer.from(r.result.data, "base64"));
    console.log("capture", s.nom, "-", await ev("document.title"));
  }
  ws.close(); proc.kill();
  setTimeout(() => { try { fs.rmSync(prof, { recursive: true, force: true }); } catch (e) {} process.exit(0); }, 1500);
})().catch((e) => { console.error(e); proc.kill(); process.exit(1); });
