import assert from "node:assert/strict";
import { asPage, pageNumbers, pageOf, rangeText, withPage } from "./paging.ts";

assert.deepEqual(pageNumbers(1, 3), [1, 2, 3], "few pages: all of them");
assert.deepEqual(pageNumbers(5, 9), [1, "gap", 4, 5, 6, "gap", 9]);
assert.deepEqual(pageNumbers(1, 9), [1, 2, 3, 4, "gap", 9]);
assert.deepEqual(pageNumbers(9, 9), [1, "gap", 6, 7, 8, 9]);
assert.deepEqual(pageNumbers(2, 9), [1, 2, 3, 4, "gap", 9]);
assert.deepEqual(pageNumbers(4, 9, 7), [1, 2, 3, 4, 5, 6, "gap", 9], "the console shows up to seven");
for (let pages = 1; pages <= 30; pages++) {
  for (let page = 1; page <= pages; page++) {
    const shown = pageNumbers(page, pages);
    assert.ok(shown.includes(page), `page ${page} of ${pages} is shown`);
    assert.ok(shown.filter((x) => x !== "gap").length <= 5, "never more than five numbers");
  }
}

assert.equal(withPage("/tasks/", 2), "/tasks/?page=2&page_size=10");
assert.equal(withPage("/tasks/?q=a", 1), "/tasks/?q=a&page=1&page_size=10");

const rows = Array.from({ length: 23 }, (_, i) => i + 1);
assert.deepEqual(pageOf(rows, 3).results, [21, 22, 23]);
assert.equal(pageOf(rows, 99).page, 3, "past the end is the last page");
assert.equal(pageOf([], 1).pages, 1);
assert.equal(asPage(rows, 2).results[0], 11, "an old whole-list answer is cut into pages");
assert.equal(asPage({ results: [1], count: 1, page: 1, pages: 1, page_size: 10 }, 1).count, 1);

assert.equal(rangeText({ count: 84, page: 3, page_size: 10 }), "21–30 of 84");
assert.equal(rangeText({ count: 23, page: 3, page_size: 10 }), "21–23 of 23");
assert.equal(rangeText({ count: 0, page: 1, page_size: 10 }), "None");

console.log("paging ok");
