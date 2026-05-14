// One-shot icon generator. Reads public/icon.svg and emits PNGs at the sizes
// referenced by the manifest / browser tabs. Run with: node scripts/gen-icons.mjs
import sharp from "sharp";
import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const pub = resolve(here, "..", "public");
const svg = await readFile(resolve(pub, "icon.svg"));

const targets = [
  { size: 192, name: "icon-192.png" },
  { size: 512, name: "icon-512.png" },
  { size: 180, name: "apple-touch-icon.png" },
  { size: 32, name: "favicon.ico" }, // PNG payload; browsers accept it under .ico
];

for (const { size, name } of targets) {
  const buf = await sharp(svg, { density: 384 })
    .resize(size, size, { fit: "cover" })
    .png()
    .toBuffer();
  await writeFile(resolve(pub, name), buf);
  console.log(`wrote ${name} (${size}x${size}, ${buf.length} bytes)`);
}
