import assert from "node:assert/strict";
import test from "node:test";
import {
  CAPTION_WORDS_MAX, captionPlace, hasRoom, keyAction, nextShowable, offerKey, progressLabel, roomForCaption, samePage, searchGuides, spotlightBox, stepAfter, visibleAreas, wordCount,
} from "../src/lib/tour/engine.ts";
import { AREA_TOURS, TUTORIAL_ROUTE, stepsForAreas } from "../src/lib/tour/steps.ts";
import { CIRCLE_GUIDES, GUIDES } from "../src/lib/tour/guides.ts";

const view = { width: 360, height: 640 };

test("only areas the person may open are offered", () => {
  const items = [{ id: "a" }, { id: "b", operatorOnly: true }, { id: "c", holderOnly: true }, { id: "d", operatorOnly: true, holderOnly: true }];
  assert.deepEqual(visibleAreas(items, { isOperator: false, isHolder: false }).map((i) => i.id), ["a"]);
  assert.deepEqual(visibleAreas(items, { isOperator: true, isHolder: false }).map((i) => i.id), ["a", "b"]);
  assert.deepEqual(visibleAreas(items, { isOperator: true, isHolder: true }).map((i) => i.id), ["a", "b", "c", "d"]);
});

test("stepAfter stops at both ends", () => {
  assert.equal(stepAfter(0, -1, 3), null);
  assert.equal(stepAfter(2, 1, 3), null);
  assert.equal(stepAfter(1, 1, 3), 2);
});

test("a step with nothing to show is skipped, going the same way", () => {
  assert.equal(nextShowable(0, 1, [true, false, false, true]), 3);
  assert.equal(nextShowable(3, -1, [true, false, true, true]), 2);
  assert.equal(nextShowable(1, 1, [true, true, false]), null);
  assert.equal(nextShowable(0, 1, []), null);
});

test("samePage ignores the query, hash and trailing slash", () => {
  assert.ok(samePage("/command-centre/finance", "/command-centre/finance?view=investments"));
  assert.ok(samePage("/command-centre/finance/", "/command-centre/finance"));
  assert.ok(!samePage("/command-centre/finance", "/command-centre/tasks"));
});

test("the spotlight stays on the screen", () => {
  assert.deepEqual(spotlightBox({ top: 2, left: 2, width: 100, height: 40 }, view), { top: 0, left: 0, width: 110, height: 50 });
  const edge = spotlightBox({ top: 600, left: 300, width: 100, height: 100 }, view);
  assert.equal(edge.left + edge.width, 360);
  assert.equal(edge.top + edge.height, 640);
});

test("the caption sits under the part, else above, and never off screen", () => {
  const card = { width: 320, height: 140 };
  const top = captionPlace({ top: 60, left: 20, width: 100, height: 40 }, card, view);
  assert.ok(top.top > 100);
  const low = captionPlace({ top: 560, left: 20, width: 100, height: 40 }, card, view);
  assert.ok(low.top + card.height <= 560);
  for (const place of [top, low, captionPlace(null, card, view)]) {
    assert.ok(place.left >= 12 && place.left + card.width <= view.width - 12 + 0.01);
    assert.ok(place.top >= 12 && place.top + card.height <= view.height);
  }
  const tall = captionPlace({ top: 20, left: 20, width: 320, height: 600 }, card, view);
  assert.ok(tall.top + card.height <= view.height);
});

test("keys", () => {
  assert.equal(keyAction("ArrowRight"), "next");
  assert.equal(keyAction("ArrowLeft"), "back");
  assert.equal(keyAction("Escape"), "exit");
  assert.equal(keyAction("a"), null);
});

test("labels and storage key", () => {
  assert.equal(progressLabel(3, 8), "3 of 8");
  assert.equal(offerKey(" Ama "), "fos.tour.offered.ama");
  assert.equal(wordCount("  one two  three "), 3);
});

test("every caption is short and every area has steps on its own page", () => {
  const hrefs = Object.keys(AREA_TOURS);
  assert.ok(hrefs.length > 20);
  for (const href of hrefs) {
    const steps = stepsForAreas([href]);
    assert.ok(steps.length >= 2, href);
    for (const step of steps) {
      assert.ok(wordCount(step.text) <= CAPTION_WORDS_MAX, `${href}: ${step.text}`);
      assert.ok(step.route === undefined || samePage(step.route, href) || href === TUTORIAL_ROUTE, `${href}: ${step.route}`);
    }
  }
});

test("a tour of several areas keeps their order and only includes asked-for areas", () => {
  const steps = stepsForAreas(["/command-centre/tasks", "/command-centre/finance"]);
  const routes = steps.map((s) => s.route);
  assert.ok(routes.indexOf("/command-centre/tasks") < routes.indexOf("/command-centre/finance"));
  assert.ok(routes.every((r) => r === "/command-centre/tasks" || r === "/command-centre/finance"));
  assert.deepEqual(stepsForAreas(["/not-an-area"]), []);
});

test("every menu area has tutorial words, and the tutorial lists no area the menu lacks", async () => {
  const { readFileSync } = await import("node:fs");
  const nav = readFileSync(new URL("../src/components/shell/navigation.ts", import.meta.url), "utf8");
  const hrefs = [...nav.matchAll(/href:\s*"(\/command-centre[^"]*)"/g)].map((m) => m[1]);
  const circle = [...nav.matchAll(/href:\s*`\$\{CIRCLE_HOME\}([^`]*)`/g)].map((m) => `/command-centre/circle${m[1]}`);
  const all = new Set([...hrefs, ...circle].filter((h) => h !== "/command-centre/search" && h !== "/command-centre/notifications"));
  all.add("/command-centre/circle");
  for (const href of all) assert.ok(AREA_TOURS[href], `no tutorial words for ${href}`);
  for (const href of Object.keys(AREA_TOURS)) assert.ok(all.has(href), `${href} is not in the menu`);
});

test("the caption never covers the part, whatever its size", () => {
  const card = { width: 320, height: 170 };
  for (const screen of [view, { width: 320, height: 568 }, { width: 768, height: 1024 }, { width: 1440, height: 900 }]) {
    for (let top = 0; top < screen.height - 40; top += 35) for (const height of [40, 120, 300, screen.height]) {
      const spot = roomForCaption(spotlightBox({ top, left: 10, width: 200, height }, screen), card, screen);
      const at = captionPlace(spot, card, screen);
      assert.ok(spot.height >= 40, `lit ${top} ${height}`);
      assert.ok(at.top >= 0 && at.top + card.height <= screen.height, `on screen ${top} ${height}`);
      assert.ok(at.top >= spot.top + spot.height || at.top + card.height <= spot.top || at.left >= spot.left + spot.width || at.left + card.width <= spot.left, `clear of it ${top} ${height}`);
    }
  }
});

test("guides: real menu areas, short captions, and nothing pressed that saves, sends or shuts down", () => {
  const changes = /^(save|send|create|submit|upload|approve|reject|revoke|start conversation|start project|add person|add event|add contact|give role|record$|draft)/i;
  const opensForm = new Set(["Record", "Give access", "Appoint", "Upload the 64-bit file of FamilyOS"]);
  for (const [href, guides] of Object.entries({ ...GUIDES, ...CIRCLE_GUIDES })) {
    assert.ok(AREA_TOURS[href], href);
    assert.equal(new Set(guides.map((g) => g.id)).size, guides.length, href);
    for (const guide of guides) {
      assert.ok(guide.steps.some((s) => s.route === href), `${href}.${guide.id} opens its page`);
      for (const step of guide.steps) {
        assert.ok(step.target, `${href}.${guide.id}: every step points at something`);
        assert.ok(wordCount(step.text) <= CAPTION_WORDS_MAX, `${href}.${guide.id}: ${step.text}`);
        const label = step.target.replace(/^tap:/, "");
        if (step.press) assert.ok(!changes.test(label) || opensForm.has(label), `${href}.${guide.id} would press ${label}`);
      }
      assert.ok(!guide.steps.at(-1).press, `${href}.${guide.id}: the last button is the person's`);
    }
  }
});

test("a guide is found by what the person wants to do", () => {
  const areas = Object.entries(GUIDES).map(([href, guides]) => ({ label: AREA_TOURS[href].label, guides }));
  const ids = (q) => searchGuides(areas, q).map((r) => r.guide.id);
  assert.ok(ids("half sibling").includes("relate"));
  assert.ok(ids("pay fund").includes("pay"));
  assert.ok(ids("lost").includes("device"));
  assert.deepEqual(ids("  "), []);
  assert.deepEqual(ids("zzz"), []);
});

test("on a phone held sideways the caption goes beside the part", () => {
  const card = { width: 320, height: 160 };
  const screen = { width: 740, height: 360 };
  const spot = { top: 150, left: 20, width: 300, height: 60 };
  assert.equal(hasRoom(spot, card, screen), true);
  const at = captionPlace(spot, card, screen);
  assert.ok(at.left >= spot.left + spot.width && at.left + card.width <= screen.width);
  assert.ok(at.top + card.height <= screen.height);
  assert.equal(hasRoom({ ...spot, left: 100, width: 540 }, card, screen), false, "too wide: the page scrolls it up instead");
});
