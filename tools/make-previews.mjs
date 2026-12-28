// The pictures in emails (mail-*.png) and link previews (og-*.png), made from the console's logos and fonts.
//   node tools/make-previews.mjs <folder of playwright-core> <chrome or chromium program>
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const [playwright, executablePath] = process.argv.slice(2);
const { chromium } = createRequire(import.meta.url)(playwright);
const file = (path, type) => `data:${type};base64,${readFileSync(join(root, path)).toString("base64")}`;
const out = join(root, "backend/apps/platform/notifications/brand_files");
const KINDS = [["family", "FamilyOS", "Your family, together."], ["circle", "Family Circle", "Close to the family."], ["ai", "FamilyAI", "Your family's assistant."]];

const browser = await chromium.launch({ executablePath });
for (const [key, name, line] of KINDS) {
  const logo = file(`apps/console/public/brand/${key}.png`, "image/png");
  const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
  await page.setContent(`<style>
    @font-face { font-family: Title; src: url(${file("apps/console/public/fonts/fraunces-latin.woff2", "font/woff2")}); font-weight: 100 900 }
    @font-face { font-family: Text; src: url(${file("apps/console/public/fonts/source-sans-3-latin.woff2", "font/woff2")}); font-weight: 200 900 }
    body { margin: 0; width: 1200px; height: 630px; display: flex; align-items: center; justify-content: center; gap: 70px;
      background: radial-gradient(circle at 26% 50%, #10291d 0, #050505 46%, #000 75%) }
    img { width: 360px; height: 360px } h1 { font: 600 82px/1.1 Title; color: #7ccfa0; margin: 0 0 18px } p { font: 400 36px/1.3 Text; color: #eef4f0; margin: 0 }
  </style><img src="${logo}"><div><h1>${name}</h1><p>${line}</p></div>`);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: join(out, `og-${key}.png`) });
  await page.setViewportSize({ width: 88, height: 88 });
  await page.setContent(`<style>body{margin:0;background:#000}img{width:88px;height:88px;display:block}</style><img src="${logo}">`);
  await page.screenshot({ path: join(out, `mail-${key}.png`) });
  await page.close();
}
await browser.close();
