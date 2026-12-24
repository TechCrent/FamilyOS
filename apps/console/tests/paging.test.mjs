import { test } from "node:test";
import assert from "node:assert/strict";
import { asPage, pageNumbers, pageOf, rangeText, withPage } from "../src/lib/paging.ts";

test("page numbers show the first, the last and the pages around the current one", () => {
  assert.deepEqual(pageNumbers(1, 5), [1, 2, 3, 4, 5]);
  assert.deepEqual(pageNumbers(10, 20), [1, "gap", 8, 9, 10, 11, 12, "gap", 20]);
  assert.deepEqual(pageNumbers(1, 20), [1, 2, 3, 4, 5, 6, "gap", 20]);
  assert.deepEqual(pageNumbers(20, 20), [1, "gap", 15, 16, 17, 18, 19, 20]);
  for (let pages = 1; pages <= 40; pages++) {
    for (let page = 1; page <= pages; page++) {
      const shown = pageNumbers(page, pages);
      assert.ok(shown.includes(page));
      assert.ok(shown.filter((x) => x !== "gap").length <= 7);
    }
  }
});

test("pages of a list, and server answers", () => {
  const rows = Array.from({ length: 23 }, (_, i) => i + 1);
  assert.deepEqual(pageOf(rows, 3).results, [21, 22, 23]);
  assert.equal(pageOf(rows, 50).page, 3);
  assert.equal(asPage(rows, 2).results[0], 11);
  assert.equal(withPage("/x/?a=1", 2), "/x/?a=1&page=2&page_size=10");
  assert.equal(rangeText({ count: 84, page: 3, page_size: 10 }), "21–30 of 84");
});
