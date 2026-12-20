// After an update, the Quick Access panel that is open must be the new version's.
//
// Decky keeps showing the panel of the version that was replaced; refreshPanel.ts
// puts the new one there. It works on Decky's internals, so this checks, against a
// stand-in for them, that it touches nothing but our own outdated panel, copes with
// the new version being loaded twice, and leaves a Decky it doesn't know alone.
//
// Run after `npm install`: node scripts/check_update_panel.mjs
import { readFileSync } from "node:fs";
import ts from "typescript";

const js = ts.transpileModule(readFileSync(new URL("../src/refreshPanel.ts", import.meta.url), "utf8"), {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { replaceOpenPanel } = await import("data:text/javascript;base64," + Buffer.from(js).toString("base64"));

let ok = 0;
let fail = 0;
const check = (name, got, want) => {
  const pass = JSON.stringify(got) === JSON.stringify(want);
  pass ? ok++ : fail++;
  console.log(`  ${pass ? "OK  " : "FAIL"} ${name}${pass ? "" : `: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`}`);
};
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

const US = "EnhancedGV";
// Decky with `open`'s panel showing. Like the real one, it lists a copy of what the
// plugin returned, and looks a plugin up by name only when asked to open it.
function decky(open) {
  const s = { plugins: [], activePlugin: open, opened: 0 };
  globalThis.window = { DeckyPluginLoader: { deckyState: {
    publicState: () => ({ plugins: s.plugins, activePlugin: s.activePlugin }),
    setActivePlugin: (name) => { s.opened++; s.activePlugin = s.plugins.find((p) => p.name === name) ?? null; },
  } } };
  s.list = (version, content) => { s.plugins = [{ name: US, version, content }]; };
  return s;
}
const old = () => ({ name: US, version: "old", content: {} });

console.log("The open panel after an update");
{
  const d = decky(old());
  const content = {};
  replaceOpenPanel(US, content);
  d.list("new", content);
  await wait(30);
  check("the old version's panel gives way to the new one's", [d.activePlugin.version, d.opened], ["new", 1]);
}
{
  const d = decky(old());
  const content = {};
  replaceOpenPanel(US, content);
  await wait(30);
  check("not before Decky lists the new version", d.opened, 0);
  d.list("new", content);
  await wait(300);
  check("then it does", d.activePlugin.version, "new");
}
{
  const d = decky(old());
  const [first, second] = [{}, {}];
  const stop = replaceOpenPanel(US, first);
  d.list("first load", first);
  await wait(30);
  stop();
  d.list("second load", second);
  replaceOpenPanel(US, second);
  await wait(30);
  check("loaded twice: the one that stays is showing", d.activePlugin.version, "second load");
}
{
  const d = decky(old());
  const content = {};
  replaceOpenPanel(US, content)();
  d.list("new", content);
  await wait(30);
  check("unloaded before its turn: it does nothing", d.opened, 0);
}
for (const [what, open] of [["another plugin's panel", { name: "Other", content: {} }], ["Decky's own list", null]]) {
  const d = decky(open);
  const content = {};
  d.list("new", content);
  replaceOpenPanel(US, content);
  await wait(30);
  check(`${what} is left alone`, [d.opened, d.activePlugin], [0, open]);
}
let thrown = 0;
process.on("uncaughtException", () => thrown++);
for (const loader of [undefined, {}, { deckyState: {} }, { deckyState: { publicState: () => ({}) } },
  { deckyState: { publicState: () => ({ plugins: [{ name: US, content: 1 }], activePlugin: old() }) } }]) {
  globalThis.window = { DeckyPluginLoader: loader };
  replaceOpenPanel(US, 1);
  await wait(10);
}
check("a Decky without these internals: no errors", thrown, 0);

console.log(`\n${ok} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
