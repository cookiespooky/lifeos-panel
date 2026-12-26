// main.js плагина ждёт модуль obsidian (перенесено из расширения VS Code 04.11). Отрисовке пульта хватает заглушки и маленького moment — те же, что у
// веб-версии (web/app/index.html) и прототипа (obsidian-plugin/prototype.html).
(function () {
  const pad = (n) => String(n).padStart(2, "0");
  function M(d) { this.d = d; }
  M.prototype.format = function (f) {
    const d = this.d;
    return String(f || "YYYY-MM-DD").replace(/YYYY|YY|MM|DD|HH|mm/g, (t) => ({
      YYYY: d.getFullYear(), YY: pad(d.getFullYear() % 100), MM: pad(d.getMonth() + 1), DD: pad(d.getDate()),
      HH: pad(d.getHours()), mm: pad(d.getMinutes()) })[t]);
  };
  M.prototype.subtract = function (n, unit) {
    const d = new Date(this.d);
    if (/^day/.test(unit)) d.setDate(d.getDate() - n);
    return new M(d);
  };
  const moment = (x) => new M(x == null ? new Date() : new Date(/^\d{4}-\d\d-\d\d$/.test(x) ? x + "T12:00:00" : x));
  moment.unix = (ts) => new M(new Date(ts * 1000));
  class Stub {}
  const stub = { Plugin: Stub, PluginSettingTab: Stub, Modal: Stub, Setting: Stub, Notice: Stub, MarkdownView: Stub,
    Platform: {}, requestUrl() {}, moment, getAllTags() {}, arrayBufferToBase64() {}, base64ToArrayBuffer() {} };
  window.require = () => stub;
  window.module = { exports: {} };
})();
