"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = process.argv[2];
assert.ok(root, "需要传入插件目录");
const nodes = new Map();
const calls = [];
let checks = 0;

// 用小型 DOM 替身运行实际表单脚本，不依赖浏览器或第三方包。
class Element {
  constructor(tag = "div") {
    this.tagName = tag;
    this.children = [];
    this.events = new Map();
    this._value = "";
    this.valueWrites = 0;
    this.dataset = {};
    this.classList = {add() {}, remove() {}, toggle() {}};
  }
  get value() { return this._value; }
  set value(value) { this._value = String(value); this.valueWrites += 1; }
  appendChild(child) { this.children.push(child); return child; }
  addEventListener(type, callback) {
    if (!this.events.has(type)) this.events.set(type, []);
    this.events.get(type).push(callback);
  }
  emit(type) {
    for (const callback of this.events.get(type) || []) {
      callback.call(this, {type, target: this, preventDefault() {}});
    }
  }
  focus() {}
}

const html = fs.readFileSync(path.join(root, "web/index.html"), "utf8");
for (const match of html.matchAll(/id="([^"]+)"/g)) nodes.set(match[1], new Element());
const dom = {
  $(selector) { return nodes.get(selector.slice(1)); },
  el(tag, options = {}, children = []) {
    const element = new Element(tag);
    Object.assign(element, {textContent: options.text || "", className: options.className || ""});
    const attrs = options.attrs || {};
    if (attrs.id) nodes.set(attrs.id, element);
    for (const [type, callback] of Object.entries(options.on || {})) element.addEventListener(type, callback);
    for (const child of [].concat(children).filter(Boolean)) element.appendChild(child);
    return element;
  },
  clear(element) { if (element) element.children = []; },
  toast() {},
  setBusy(button, busy) { button.disabled = busy; },
  formatSeconds(value) { return String(value); }
};
const api = {};
for (const method of ["post", "put"]) {
  api[method] = async (endpoint, payload) => {
    calls.push({method, endpoint, payload: JSON.parse(JSON.stringify(payload))});
  };
}
api.isAuthError = () => false;
api.errorMessage = (error) => String(error.message || error);
const context = vm.createContext({
  WB_DOM: dom,
  WB_I18N: {getLocale() { return "zh"; }, t(key) { return key; }},
  WB_API: api,
  WB_ENTRIES: {async load() {}},
  document: {addEventListener() {}}
});
context.window = context;
for (const name of ["forms.js", "editor.js"]) {
  vm.runInContext(fs.readFileSync(path.join(root, "web", name), "utf8"), context, {filename: name});
}
context.WB_EDITOR.init();

function open(probability = 1, template = "default") {
  calls.length = 0;
  context.WB_EDITOR.open({name: "numeric-test", content: "输入回归", probability, template});
  return nodes.get("e-f-probability");
}
function input(element, value) {
  element.value = value;
  const writes = element.valueWrites;
  element.emit("input");
  assert.equal(element.valueWrites, writes, "输入期间不应回写数字框");
  assert.equal(element.value, value, "输入中的原始文本应保留");
}
function type(element, text) {
  input(element, "");
  for (const char of text) input(element, element.value + char);
}
async function save(expected) {
  nodes.get("entry-form").emit("submit");
  await new Promise(setImmediate);
  assert.equal(calls.length, 1, "只应保存一次");
  assert.equal(calls[0].payload.probability, expected);
  assert.equal(typeof calls[0].payload.probability, "number");
  const saved = calls[0].payload;
  context.WB_EDITOR.open(saved);
  assert.equal(nodes.get("e-f-probability").value, String(expected));
  assert.equal(nodes.get("e-f-probability-range").value, String(expected));
  checks += 1;
  return saved;
}

async function main() {
  for (const value of ["0.5", "0.05", "0.01", "0.99", "0", "1", ".5", "0.50"]) {
    type(open(), value);
    await save(Number(value));
  }
  const zero = open(0);
  assert.equal(zero.value, "0", "已有的合法零值不能被默认值替换");
  checks += 1;
  for (const [raw, expected] of [["2", 1], ["-0.1", 0], ["", 0], ["0.", 0], ["n/a", 0]]) {
    const element = open();
    input(element, raw);
    element.emit("blur");
    assert.equal(element.value, String(expected), "结束编辑时沿用原来的范围校正");
    await save(expected);
  }
  const element = open();
  const range = nodes.get("e-f-probability-range");
  range.value = "0.37";
  range.emit("input");
  assert.equal(element.value, "0.37", "拖动滑块仍应立即更新数字框");
  await save(0.37);
  open();
  for (const [key, value] of [["priority", "75"], ["duration", "300"], ["times", "2"]]) {
    const integer = nodes.get("e-f-" + key);
    type(integer, value);
    integer.emit("blur");
    assert.equal(integer.value, value);
  }
  const saved = await save(1);
  assert.equal(saved.priority, 75);
  assert.equal(saved.duration, 300);
  assert.equal(saved.times, 2);
  type(open(0.05, "chance"), "0.5");
  await save(0.5);
  console.log(JSON.stringify({checks, status: "passed", scope: "数字输入、滑块、保存与重开"}));
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
