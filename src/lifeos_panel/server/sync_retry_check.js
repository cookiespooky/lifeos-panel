// Run the shipped client against the disposable HTTP server used in runtime_check.
const fs = require("node:fs"), assert = require("node:assert/strict");
const crypto = require("node:crypto").webcrypto;
const text = fs.readFileSync(require("node:path").join(__dirname, "../obsidian_plugin/main.js"), "utf8");
const source = text.slice(text.indexOf("const sha1 = async"), text.indexOf("function withSource("));
const {syncRun, sha1, syncable, conflictName} = Function("crypto","base64ToArrayBuffer", source +
  "\nreturn {syncRun, sha1, syncable, conflictName};")(crypto, value => Buffer.from(value,"base64"));
const [url, folder] = process.argv.slice(2);
const mem = {"Retry.md":"phone", "upload.md":"up", "test.session-wal":"private"};
const local = {
  async list(skip) {
    const hashes = {};
    for (const [k,v] of Object.entries(mem)) if (syncable(k,skip)) hashes[k] = await sha1(Buffer.from(v));
    return hashes;
  },
  read: k => btoa(mem[k]),
  write: (k,v) => { mem[k] = atob(v); },
  createCopy(k,v) { assert(!(k in mem)); mem[k] = atob(v); },
  trash: k => {delete mem[k];},
};
async function call(route, data) {
  const res = await fetch(url + "/sync/" + route, {
    method: data ? "POST":"GET", headers: {Authorization:"Bearer fixture-token"},
    body: data ? JSON.stringify(data):undefined,
  });
  if (!res.ok) throw Error("HTTP " + res.status);
  return res.json();
}
let interrupt = true;
const remote = {
  list: () => call("list"),
  get: p => call("file?path="+encodeURIComponent(p)),
  async put(path,base,data) {
    const result = await call("put",{path,base,data});
    if (interrupt && path.startsWith("Retry (")) {
      interrupt = false;
      throw Error("lost acknowledgement");
    }
    return result;
  },
};
const host = k => require("node:path").join(folder,k);
let base = {"Retry.md":"previous"};
async function sync() {
  const res = await syncRun({local,remote,base,device:"test",date:"02.03"});
  base = res.base;
  return res.summary;
}
(async () => {
  fs.writeFileSync(host("Retry.md"),"desktop");
  fs.writeFileSync(host("download.md"),"down");
  const copy = conflictName("Retry.md","test","02.03");
  const first = await sync();
  assert.deepEqual(first.errors,["Retry.md: lost acknowledgement"]);
  assert(!fs.existsSync(host("test.session-wal")));
  assert.equal(mem["download.md"],"down");
  assert.equal(fs.readFileSync(host("upload.md"),"utf8"),"up");
  assert.deepEqual((await sync()).errors,[]);
  assert.equal(mem["Retry.md"],"desktop");
  assert.equal(mem[copy],"phone");
  mem[copy] = "owner edit";
  mem["Retry.md"] = "second phone";
  fs.writeFileSync(host("Retry.md"),"second desktop");
  const second = await sync();
  assert.deepEqual(second.errors,[]);
  assert.equal(second.conflicts.length,1);
  assert.notEqual(copy,second.conflicts[0]);
  assert.equal(mem["Retry.md"],"second desktop");
  assert.equal(mem[second.conflicts[0]],"second phone");
  assert.equal(mem[copy],"owner edit");
  assert.equal(fs.readFileSync(host(copy),"utf8"),"owner edit");
  for (const changes of Object.values(await sync())) assert.deepEqual(changes,[]);
})().catch(error=>{console.error(error);process.exitCode=1;});
