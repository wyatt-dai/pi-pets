#!/usr/bin/env node
// 把 pet-bundle/yotsugi-bundle.zip 装进本机 pi-pets 插件的宠物库，并设为当前宠物。
// 用的是插件自身的 import.cjs / library.cjs，所以结果与「宠物设置 → 导入 ZIP」完全一致。
// 注意：插件运行时会在内存里保留一份宠物库，装完请在 PI Desktop 里重载 Pi Pets 插件。
"use strict";
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const ROOT = path.dirname(path.dirname(path.resolve(__filename)));
const zipPath = path.join(ROOT, "yotsugi-bundle.zip");
const plugin =
  process.argv[2] ||
  path.join(os.homedir(), "workspace/pi-pets/package");
const dataRoot =
  process.argv[3] ||
  path.join(os.homedir(), ".pi-desktop/plugins/data/io.github.hawchou1995.pi-pets");

const { fromZip } = require(path.join(plugin, "lib/import.cjs"));
const { openLibrary } = require(path.join(plugin, "lib/library.cjs"));

const pack = fromZip(fs.readFileSync(zipPath));
const lib = openLibrary(dataRoot);
const id = lib.put(pack, { activate: true });
// 同一个宠物重新打包会换 zip 哈希 → 换 id，这里清掉同名的旧条目，避免库里堆重复的宠物。
for (const pet of lib.snapshot().pets) {
  if (pet.id !== id && pet.name === pack.name) lib.remove(pet.id);
}
lib.choose(id);
console.log("已安装:", pack.name, "id =", id);
console.log(JSON.stringify(lib.snapshot(), null, 2));
