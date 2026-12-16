// Offline behavioral smoke test of the studio renderer using a minimal DOM.
const fs = require('fs'), vm = require('vm'), assert = require('assert');
class Node {
  constructor(tag = '') { this.tag = tag; this.children = []; this.style = {}; this.attrs = {}; this.classList = {toggle(){}}; this.textContent = ''; this.value = ''; }
  appendChild(x) { if (x.tag === '#fragment') this.children.push(...x.children); else this.children.push(x); return x; }
  replaceChildren() { this.children = []; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  addEventListener() {}
  getAttribute(k) { return this.attrs[k]; }
  set innerHTML(v) { this._html = v; }
  get innerHTML() { return this._html; }
}
const els = Object.fromEntries(['shiftgui-modules-grid','shiftgui-hud-stage','shiftgui-hud-wrap','shiftgui-active-count','shiftgui-search'].map(x => [x,new Node()]));
const context = { console, setTimeout, clearTimeout, state: {config:{}}, $: id => els[id] || null,
  document: {createElement: tag => new Node(tag), createDocumentFragment: () => new Node('#fragment'), querySelectorAll: () => []} };
vm.createContext(context);
const source = fs.readFileSync('ui/app.js','utf8');
vm.runInContext(source.slice(source.indexOf('const SHIFT_GUI_META ='), source.indexOf('function wireShiftGuiEvents()')), context);
vm.runInContext(`shiftGuiState = { modules: {
  fps:{category:'hud',enabled:true,x:2,y:3}, coords:{category:'hud',enabled:true},
  fullbright:{category:'visuals',enabled:false}, no_bobbing:{category:'visuals',enabled:false}
}}; renderShiftGuiStudio(); renderShiftGuiStudio();`, context);
assert.equal(els['shiftgui-modules-grid'].children.length, 3, 'refresh should replace cards and omit unavailable modules');
assert.equal(els['shiftgui-active-count'].textContent, '1 / 3 ON');
assert(!els['shiftgui-modules-grid'].children.some(c => c.innerHTML.includes('Coordinates')));
console.log('Shift GUI renderer: supported modules and repeated refresh passed');
