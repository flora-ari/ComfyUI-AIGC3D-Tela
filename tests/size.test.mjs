import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { getNodeMenuItems } from "../web/size.js";

function videoNode(extra = {}) {
  const events = [];
  const widgets = [
    { name: "prompt", value: "保持其他控件不变" },
    { name: "width", value: 960, callback(value) { events.push([this.name, value]); } },
    { name: "height", value: 544, callback(value) { events.push([this.name, value]); } },
    { name: "seconds", value: 5 },
  ];
  const node = {
    type: "AIGC3D_TelaVideo",
    widgets,
    inputs: [],
    graph: {
      beforeChange() { events.push("before"); },
      afterChange() { events.push("after"); },
    },
    onWidgetChanged(name, value, oldValue, widget) {
      assert.equal(widget, widgets.find((item) => item.name === name));
      events.push(["changed", name, value, oldValue]);
    },
    setDirtyCanvas(...args) { events.push(["dirty", ...args]); },
    ...extra,
  };
  return { node, events };
}

const values = (node) => node.widgets.map((widget) => widget.value);
const actions = (node) => getNodeMenuItems(node)[0].submenu.options;

function serialize(node) {
  return JSON.parse(JSON.stringify({
    type: node.type,
    inputs: node.inputs,
    widgets_values: values(node),
  }));
}

test("menu has exactly one swap and the four requested presets", () => {
  const { node } = videoNode();
  const menu = getNodeMenuItems(node);
  assert.equal(menu.length, 1);
  assert.equal(menu[0].content, "Tela · 视频尺寸");
  assert.equal(menu[0].disabled, false);
  assert.deepEqual(actions(node).map((item) => item.content), [
    "交换宽高", "横屏 960 × 544", "竖屏 544 × 960", "横屏 1280 × 736", "竖屏 736 × 1280",
  ]);
});

test("swap is atomic for callbacks and preserves widgets and their order", () => {
  const { node, events } = videoNode();
  const widgets = [...node.widgets];
  node.widgets[1].callback = function (value) {
    assert.equal(this, widgets[1]);
    assert.deepEqual(values(node), ["保持其他控件不变", 544, 960, 5]);
    events.push([this.name, value]);
  };
  actions(node)[0].callback();
  assert.deepEqual(values(node), ["保持其他控件不变", 544, 960, 5]);
  assert.deepEqual(node.widgets, widgets);
  assert.deepEqual(events, [
    "before", ["width", 544], ["changed", "width", 544, 960],
    ["height", 960], ["changed", "height", 960, 544], "after", ["dirty", true, true],
  ]);
});

test("all presets update ordinary widget values that survive JSON serialization", () => {
  const sizes = [[960, 544], [544, 960], [1280, 736], [736, 1280]];
  for (const [index, size] of sizes.entries()) {
    const { node } = videoNode();
    actions(node)[index + 1].callback();
    const saved = serialize(node);
    assert.deepEqual(saved.widgets_values, ["保持其他控件不变", ...size, 5]);
    assert.deepEqual(saved.inputs, []);
    const { node: restored } = videoNode();
    restored.widgets.forEach((widget, i) => { widget.value = saved.widgets_values[i]; });
    assert.deepEqual(serialize(restored), saved);
    assert.deepEqual(Object.keys(node).sort(), [
      "type", "widgets", "inputs", "graph", "onWidgetChanged", "setDirtyCanvas",
    ].sort());
  }
});

test("one linked dimension blocks both changes, including link id zero", () => {
  for (const name of ["width", "height"]) {
    for (const link of [0, 7, "link-id"]) {
      for (const input of [{ name, link }, { name: "converted", widget: { name }, link }]) {
        const { node, events } = videoNode({ inputs: [input] });
        const before = serialize(node);
        assert.equal(getNodeMenuItems(node)[0].disabled, true);
        for (const action of actions(node)) {
          assert.equal(action.disabled, true);
          action.callback();
        }
        assert.deepEqual(serialize(node), before);
        assert.deepEqual(events, []);
      }
    }
  }
});

test("a connection created while a menu is open is rechecked at click time", () => {
  const { node, events } = videoNode();
  const menuActions = actions(node);
  node.inputs.push({ name: "width", link: 0 });
  const before = serialize(node);
  for (const action of menuActions) action.callback();
  assert.deepEqual(serialize(node), before);
  assert.deepEqual(events, []);
});

test("unconnected converted widgets and unrelated connected inputs remain usable", () => {
  const { node } = videoNode({ inputs: [
    { name: "width", link: null }, { name: "height" }, { name: "prompt", link: 1 },
  ] });
  const inputs = structuredClone(node.inputs);
  actions(node)[4].callback();
  assert.deepEqual(values(node), ["保持其他控件不变", 736, 1280, 5]);
  assert.deepEqual(node.inputs, inputs);
});

test("missing or disabled dimensions cannot cause a partial edit", () => {
  for (const name of ["width", "height"]) {
    for (const missing of [false, true]) {
      const { node, events } = videoNode();
      if (missing) node.widgets = node.widgets.filter((widget) => widget.name !== name);
      else node.widgets.find((widget) => widget.name === name).disabled = true;
      const before = serialize(node);
      for (const action of actions(node)) action.callback();
      assert.deepEqual(serialize(node), before);
      assert.deepEqual(events, []);
    }
  }
});

test("swap reads current values rather than a stale menu snapshot", () => {
  const { node } = videoNode();
  const swap = actions(node)[0];
  node.widgets[1].value = 1280;
  node.widgets[2].value = 736;
  swap.callback();
  assert.deepEqual(values(node), ["保持其他控件不变", 736, 1280, 5]);
  actions(node)[0].callback();
  assert.deepEqual(values(node), ["保持其他控件不变", 1280, 736, 5]);
});

test("only the exact Tela video node type receives the menu", () => {
  for (const type of ["AIGC3D_TelaSegments", "EmptyLatentImage", "AIGC3D_TelaVideoExtra", undefined]) {
    const { node, events } = videoNode({ type });
    const before = serialize(node);
    assert.deepEqual(getNodeMenuItems(node), []);
    assert.deepEqual(serialize(node), before);
    assert.deepEqual(events, []);
  }
  const { node } = videoNode({ type: "custom title", comfyClass: "AIGC3D_TelaVideo" });
  assert.equal(getNodeMenuItems(node).length, 1);
});

test("an unattached node and widgets without callbacks still support presets", () => {
  const { node, events } = videoNode({ graph: undefined, onWidgetChanged: undefined });
  node.widgets.forEach((widget) => { delete widget.callback; });
  actions(node)[3].callback();
  assert.deepEqual(values(node), ["保持其他控件不变", 1280, 736, 5]);
  assert.deepEqual(events, [["dirty", true, true]]);
});

test("entry point uses the native extension hook without patching node prototypes", async () => {
  const entry = await readFile(new URL("../web/tela.js", import.meta.url), "utf8");
  assert.match(entry, /from "\.\.\/\.\.\/scripts\/app\.js"/);
  assert.match(entry, /app\.registerExtension\(\{ name: "AIGC3D\.Tela\.VideoSize", getNodeMenuItems \}\)/);
  assert.doesNotMatch(entry, /prototype|fetch\(|AICG3D|widgets_values|serializeValue/);
});
