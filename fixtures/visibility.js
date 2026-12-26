// Exercise the complete plugin with synthetic Obsidian objects, without network access.
const fs = require("fs"), vm = require("vm"), assert = require("assert");
const source = fs.readFileSync(__dirname + "/../src/lifeos_panel/obsidian_plugin/main.js", "utf8");
const obsidian = {
  Plugin: class {}, PluginSettingTab: class {}, Modal: class {}, Notice: class {}, Setting: class {},
  MarkdownView: class {}, Platform: {}, getAllTags: c => c.tags,
};
const box = { module: { exports: {} }, require: id => { assert.equal(id, "obsidian"); return obsidian; } };
vm.runInNewContext(source + "\nmodule.exports.configure = setConfig;", box);
const Plugin = box.module.exports;
Plugin.configure("notes: [notes]\nprivate_tag: private\n");
const plugin = new Plugin();
const notes = {
  "notes/home.md": "# Home\n[[future]] ![[notes/picture.png]]",
  "notes/picture.png": "not a note",
  "notes/local.md": "---\ntags:\n  - private\n---\n# Hidden\n",
  "notes/cache.md": "# Hidden by cache",
  "notes/first.md": "[[notes/second]] [[notes/local]]",
  "notes/second.md": "[[notes/first]]",
  "notes/public.md": "# Safe\n[[notes/a0]]",
};
for (let i=0; i<10; i++) for (const id of ["a","b"])
  notes["notes/" + id + i + ".md"] = i === 9 ? "# Leaf" : "[[a" + (i+1) + "]] [[b" + (i+1) + "]]";
const files = Object.fromEntries(Object.keys(notes).map(path => [path, {path, extension:path.split(".").pop(),
  basename:path.split("/").pop().split(".")[0]}]));
const folder = {path:"notes", children:Object.values(files)};
let reads = 0, scans = 0;
plugin.app = {
  vault: {
    getMarkdownFiles: () => { scans++; return folder.children.filter(f => f.extension === "md"); },
    getAbstractFileByPath: p => p === "notes" ? folder : files[p],
    cachedRead: async f => { reads++; return notes[f.path]; },
  },
  metadataCache:{getFileCache: f => ({tags:f.path === "notes/cache.md" ? ["#private"] : []}), resolvedLinks:{}},
};
(async () => {
  const api = plugin.vaultApi(files["notes/home.md"]);
  const visible = await api.list("notes/");
  assert(visible.includes("notes/home.md") && visible.includes("notes/public.md"));
  assert.deepStrictEqual(visible, await api.list("notes"));
  for (const name of ["first","second","local","cache"]) {
    const path = "notes/" + name + ".md";
    assert(!visible.includes(path));
    assert.equal(await api.read(path), "Note unavailable");
  }
  assert(reads <= folder.children.length * 2 && scans <= 2, JSON.stringify({reads,scans}));
  notes["notes/public.md"] += "\n#private";
  assert.equal(await plugin.vaultApi(files["notes/home.md"]).read("notes/public.md"), "Note unavailable");
  plugin.app.vault.adapter = {
    exists: async p => p === ".lifeos/state/chat-settings.json",
    read: async p => JSON.stringify({permissions:{deny:["Read(notes/home.md)"]}})
  };
  const again = () => plugin.vaultApi(files["notes/home.md"]);
  const hidden = await again().read("notes/home.md");
  assert.equal(hidden, "Note unavailable", "Unindexed read ban must hide the current note");
  assert.notEqual(await again().read("notes/a0.md"), "Note unavailable");
  plugin.app.vault.adapter.read = async () => "{";
  assert.equal(await again().read("notes/home.md"), "Note unavailable");
  plugin.app.vault.adapter.read = async () => { throw Error("unreadable"); };
  assert.equal(await again().read("notes/home.md"), "Note unavailable");
  plugin.app.vault.adapter.exists = async () => false;
  assert.notEqual(await again().read("notes/home.md"), "Note unavailable");
  console.log("Visibility and bounded graph reads passed", reads, scans);
})().catch(err => {console.error(err); process.exitCode = 1;});
