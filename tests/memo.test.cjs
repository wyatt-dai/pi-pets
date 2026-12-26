"use strict";
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os");
const { openMemo, MEMO_FILE, MEMO_LIMITS } = require("../package/lib/memo.cjs");

function setup(t) {
  const root = fs.mkdtempSync(path.join(process.env.PI_SCRATCH_DIR || os.tmpdir(), "pet-memo-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  return root;
}

test("what the user wrote is still there on the next morning", (t) => {
  const root = setup(t),
    memo = openMemo(root);
  assert.deepEqual(memo.read(), []);
  const saved = memo.write([{ id: "m_a", text: "交周报", createdAt: 1000 }]);
  assert.deepEqual(saved, [{ id: "m_a", text: "交周报", done: false, createdAt: 1000, doneAt: null }]);
  assert.deepEqual(openMemo(root).read(), saved);
  assert.ok(fs.existsSync(path.join(root, MEMO_FILE)));
});

test("a finished entry keeps the moment it was finished, an unfinished one carries none", (t) => {
  const root = setup(t),
    memo = openMemo(root);
  const [done] = memo.write([{ id: "m_a", text: "买牛奶", done: true, createdAt: 1000, doneAt: 2000 }]);
  assert.deepEqual(done, { id: "m_a", text: "买牛奶", done: true, createdAt: 1000, doneAt: 2000 });
  const [open] = memo.write([{ id: "m_b", text: "写周报", done: false, createdAt: 1000, doneAt: 2000 }]);
  assert.equal(open.done, false);
  assert.equal(open.doneAt, null);
});

test("text is one trimmed line, capped, and an empty entry is not an entry", (t) => {
  const root = setup(t),
    memo = openMemo(root);
  const saved = memo.write([
    { id: "m_a", text: "  第一行\n\n第二行  " },
    { id: "m_b", text: "   " },
    { id: "m_c", text: 42 },
    { id: "m_d", text: "长".repeat(500) },
  ]);
  assert.deepEqual(
    saved.map((item) => item.text),
    ["第一行 第二行", "长".repeat(MEMO_LIMITS.MAX_TEXT)],
  );
});

test("a repeated or unusable id never overwrites another entry", (t) => {
  const root = setup(t),
    memo = openMemo(root);
  const saved = memo.write([
    { id: "m_a", text: "第一条" },
    { id: "m_a", text: "第二条" },
    { id: "../etc/passwd", text: "第三条" },
    { text: "第四条" },
  ]);
  assert.deepEqual(
    saved.map((item) => item.text),
    ["第一条", "第三条", "第四条"],
  );
  assert.equal(new Set(saved.map((item) => item.id)).size, saved.length);
  assert.ok(/^m_[A-Za-z0-9_-]{1,60}$/.test(saved[1].id));
});

test("nonsense input is refused and never overwrites a good list", (t) => {
  const root = setup(t),
    memo = openMemo(root);
  memo.write([{ id: "m_a", text: "留着" }]);
  for (const bad of [null, {}, { items: "no" }, "list", 7]) {
    assert.throws(() => memo.write(bad), /Invalid memo list/);
  }
  assert.deepEqual(
    memo.read().map((item) => item.text),
    ["留着"],
  );
});

test("the list is capped so a runaway writer cannot fill the data directory", (t) => {
  const root = setup(t),
    memo = openMemo(root);
  const many = Array.from({ length: MEMO_LIMITS.MAX_ITEMS + 50 }, (_, i) => ({ id: `m_${i}`, text: `第 ${i} 条` }));
  assert.equal(memo.write(many).length, MEMO_LIMITS.MAX_ITEMS);
});

test("a write leaves no temporary file behind", (t) => {
  const root = setup(t),
    memo = openMemo(root);
  memo.write([{ id: "m_a", text: "一" }]);
  memo.write([{ id: "m_a", text: "二" }]);
  assert.deepEqual(fs.readdirSync(root), [MEMO_FILE]);
  assert.deepEqual(
    memo.read().map((item) => item.text),
    ["二"],
  );
});

test("a corrupt or empty file reads as no memo instead of throwing", (t) => {
  const root = setup(t),
    memo = openMemo(root);
  fs.writeFileSync(path.join(root, MEMO_FILE), "{not json");
  assert.deepEqual(memo.read(), []);
  fs.writeFileSync(path.join(root, MEMO_FILE), '"text"');
  assert.deepEqual(memo.read(), []);
  // A bare array (hand-edited file) is still read.
  fs.writeFileSync(path.join(root, MEMO_FILE), JSON.stringify([{ id: "m_a", text: "手写的" }]));
  assert.deepEqual(
    memo.read().map((item) => item.text),
    ["手写的"],
  );
});
