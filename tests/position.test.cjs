"use strict";
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os");
const { openPosition, POSITION_FILE } = require("../package/lib/position.cjs");

function setup(t) {
  const root = fs.mkdtempSync(path.join(process.env.PI_SCRATCH_DIR || os.tmpdir(), "pet-pos-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  return root;
}

test("a stored point is read back on the next launch", (t) => {
  const root = setup(t),
    first = openPosition(root);
  assert.equal(first.read(), null);
  assert.deepEqual(first.write({ x: 2395.4, y: 213.6 }), { x: 2395, y: 214 });
  assert.deepEqual(openPosition(root).read(), { x: 2395, y: 214 });
  assert.ok(fs.existsSync(path.join(root, POSITION_FILE)));
});

test("a newer point replaces the old one without leaving temporary files behind", (t) => {
  const root = setup(t),
    pos = openPosition(root);
  pos.write({ x: 100, y: 200 });
  pos.write({ x: 300, y: 400 });
  assert.deepEqual(pos.read(), { x: 300, y: 400 });
  assert.deepEqual(fs.readdirSync(root), [POSITION_FILE]);
});

test("nonsense input is refused and never overwrites a good point", (t) => {
  const root = setup(t),
    pos = openPosition(root);
  pos.write({ x: 10, y: 20 });
  for (const bad of [null, {}, { x: "left", y: 2 }, { x: NaN, y: 1 }, { x: 1e9, y: 0 }, { x: Infinity, y: 0 }]) {
    assert.throws(() => pos.write(bad), /Invalid position/);
  }
  assert.deepEqual(pos.read(), { x: 10, y: 20 });
});

test("a corrupt or empty file reads as no point instead of throwing", (t) => {
  const root = setup(t),
    pos = openPosition(root);
  fs.writeFileSync(path.join(root, POSITION_FILE), "{not json");
  assert.equal(pos.read(), null);
  fs.writeFileSync(path.join(root, POSITION_FILE), "[]");
  assert.equal(pos.read(), null);
});
