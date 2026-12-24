const sharp = require(process.argv[2]);
const out = process.argv[3];
const fs = require("fs");
const defs = `
<linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
 <stop offset="0" stop-color="#0E3A25"/><stop offset=".22" stop-color="#2E7D4F"/>
 <stop offset=".44" stop-color="#B4EBCB"/><stop offset=".6" stop-color="#52B788"/>
 <stop offset="1" stop-color="#174D32"/></linearGradient>
<linearGradient id="gv" x1="0" y1="0" x2="0" y2="1">
 <stop offset="0" stop-color="#9FE0BB"/><stop offset=".35" stop-color="#52B788"/>
 <stop offset=".7" stop-color="#2E7D4F"/><stop offset="1" stop-color="#7CCFA0"/></linearGradient>
<linearGradient id="d" x1="0" y1="0" x2="1" y2="1">
 <stop offset="0" stop-color="#3A3A3A"/><stop offset=".5" stop-color="#1A1A1A"/><stop offset="1" stop-color="#0A0A0A"/></linearGradient>
<linearGradient id="fade" x1="0" y1="1" x2="1" y2="0">
 <stop offset="0" stop-color="#7CCFA0"/><stop offset=".35" stop-color="#52B788"/><stop offset=".62" stop-color="#1F5C3D"/><stop offset=".85" stop-color="#222"/><stop offset="1" stop-color="#151515"/></linearGradient>
<radialGradient id="sp" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#F2FFF7"/><stop offset=".35" stop-color="#9FE8BE"/><stop offset="1" stop-color="#52B788"/></radialGradient>
<filter id="brush" filterUnits="userSpaceOnUse" x="-200" y="-200" width="1424" height="1424">
 <feTurbulence type="fractalNoise" baseFrequency="0.0012 0.55" numOctaves="2" seed="7" result="n"/>
 <feColorMatrix in="n" type="saturate" values="0" result="gn"/>
 <feComposite in="SourceGraphic" in2="gn" operator="arithmetic" k1="0.55" k2="0.78" k3="0" k4="0" result="m"/>
 <feComposite in="m" in2="SourceGraphic" operator="in"/></filter>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="22"/></filter>`;
const edge = 'stroke="#C9F2DA" stroke-opacity=".55" stroke-width="3"';
// FamilyOS: a ribbon F with a dark fold under each bar and a dark tail at the foot
const F = `<g transform="translate(-95 -40)">
<path d="M372 842 Q392 905 520 890 L720 862 Q760 856 748 820 L486 846 Z" fill="url(#d)"/>
<path d="M486 372 L800 372 L784 418 L540 418 Q500 418 486 452 Z" fill="url(#d)"/>
<path d="M486 590 L716 590 L702 632 L486 632 Z" fill="url(#d)"/>
<g filter="url(#brush)">
<path d="M372 846 L372 410 Q372 246 540 246 L842 246 L810 372 L540 372 Q486 372 486 420 L486 846 Z" fill="url(#g)" ${edge}/>
<path d="M486 488 L760 488 L730 590 L486 590 Z" fill="url(#g)" ${edge}/>
</g></g>`;
// Circle: two linked rings, the green one over the dark one at the foot
const ringA = `<circle cx="420" cy="512" r="225" fill="none" stroke="url(#gv)" stroke-width="92" filter="url(#brush)"/>`;
const ringB = `<circle cx="604" cy="512" r="225" fill="none" stroke="url(#d)" stroke-width="92"/>
<circle cx="604" cy="512" r="271" fill="none" stroke="#6FC495" stroke-opacity=".35" stroke-width="3"/>`;
const CIRCLE = `<clipPath id="low"><rect x="0" y="512" width="1024" height="512"/></clipPath>
${ringA}${ringB}<g clip-path="url(#low)">${ringA}</g>`;
// FamilyAI: an open ribbon arc, green fading to dark, around a four-point spark with a small second spark
function arc(cx, cy, r, w, a0, a1) {
  const p = (a, rr) => [cx + rr * Math.cos(a * Math.PI / 180), cy + rr * Math.sin(a * Math.PI / 180)];
  const big = (a1 - a0) > 180 ? 1 : 0, ro = r + w / 2, ri = r - w / 2;
  const [x1, y1] = p(a0, ro), [x2, y2] = p(a1, ro), [x3, y3] = p(a1, ri), [x4, y4] = p(a0, ri);
  return `M${x1} ${y1} A${ro} ${ro} 0 ${big} 1 ${x2} ${y2} L${x3} ${y3} A${ri} ${ri} 0 ${big} 0 ${x4} ${y4} Z`;
}
const ARC = `<path d="${arc(512, 520, 300, 120, -25, 255)}" fill="url(#fade)" filter="url(#brush)" ${edge}/>`;
const star = (cx, cy, R, r) => `M${cx} ${cy - R} Q${cx + r} ${cy - r} ${cx + R} ${cy} Q${cx + r} ${cy + r} ${cx} ${cy + R} Q${cx - r} ${cy + r} ${cx - R} ${cy} Q${cx - r} ${cy - r} ${cx} ${cy - R} Z`;
const SPARK = `<path d="${star(512, 520, 150, 22)}" fill="#52B788" opacity=".75" filter="url(#glow)"/>
<path d="${star(512, 520, 150, 22)}" fill="url(#sp)"/><path d="${star(640, 230, 52, 9)}" fill="url(#sp)" opacity=".9"/>`;
const svg = (body, bg, vb = "0 0 1024 1024", w = 1024, h = 1024) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="${vb}"><defs>${defs}</defs>${bg ? '<rect x="-2000" y="-2000" width="6000" height="6000" fill="#000"/>' : ""}${body}</svg>`;
const scaled = (body, s) => `<g transform="translate(${512 - 512 * s} ${512 - 512 * s}) scale(${s})">${body}</g>`;
async function png(file, s, opts = {}) { await sharp(Buffer.from(s)).png().toFile(out + "/" + file); }
async function jpg(file, s) { await sharp(Buffer.from(s)).flatten({ background: "#000" }).jpeg({ quality: 92 }).toFile(out + "/" + file); }
(async () => {
  for (const d of ["family", "outsider", "familyai", "console"]) fs.mkdirSync(out + "/" + d, { recursive: true });
  for (const [dir, body] of [["family", F], ["outsider", CIRCLE]]) {
    await png(`${dir}/icon.png`, svg(body, true));
    await png(`${dir}/adaptive-foreground.png`, svg(scaled(body, 0.62), false));
    await png(`${dir}/logo-mark.png`, svg(body, false, "0 0 1024 1024", 512, 512));
    await jpg(`${dir}/logo.jpeg`, svg(body, true, "0 0 1024 1024", 2048, 2048));
  }
  await png("family/favicon.png", svg(body = F, false, "0 0 1024 1024", 48, 48));
  const AI = ARC + SPARK;
  await png("familyai/icon.png", svg(AI, true));
  await png("familyai/adaptive-foreground.png", svg(scaled(AI, 0.62), false));
  await png("familyai/logo.png", svg(AI, true, "150 120 724 820", 302, 342));
  await png("familyai/logo-mark.png", svg(AI, false, "140 100 744 878", 255, 301));
  await png("familyai/logo-c.png", svg(ARC, false, "140 100 744 878", 255, 301));
  await png("familyai/logo-spark.png", svg(`<path d="${star(512, 520, 150, 22)}" fill="url(#sp)"/>`, false, "352 360 320 320", 140, 140));
  await png("familyai/glow.png", `<svg xmlns="http://www.w3.org/2000/svg" width="360" height="520"><defs><radialGradient id="r" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#52B788" stop-opacity=".49"/><stop offset="1" stop-color="#52B788" stop-opacity="0"/></radialGradient></defs><ellipse cx="180" cy="260" rx="180" ry="260" fill="url(#r)"/></svg>`);
  await png("console/family.png", svg(F, false, "0 0 1024 1024", 256, 256));
  await png("console/circle.png", svg(CIRCLE, false, "0 0 1024 1024", 256, 256));
  await png("console/ai.png", svg(AI, false, "0 0 1024 1024", 256, 256));
  console.log("done");
})();
