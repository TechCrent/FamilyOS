import assert from "node:assert/strict";
import { actionsForChannel } from "./contacts.ts";

const labels = (c) => actionsForChannel(c).map((a) => a.label);

assert.deepEqual(labels({ channel_type: "mobile", value: "+233 24 000 0000" }), ["Call", "Text"]);
assert.equal(actionsForChannel({ channel_type: "mobile", value: "+233 24 000 0000" })[0].url, "tel:+233240000000");
assert.deepEqual(labels({ channel_type: "landline", value: "030 000 000" }), ["Call"], "landlines can't take texts");
assert.equal(actionsForChannel({ channel_type: "whatsapp", value: "+233 24 000 0000" })[0].url, "https://wa.me/233240000000");
assert.equal(actionsForChannel({ channel_type: "email", value: "a@b.example" })[0].url, "mailto:a@b.example");
assert.deepEqual(labels({ channel_type: "postal", value: "PO Box 1" }), []);
assert.deepEqual(labels({ channel_type: "mobile", value: " " }), []);

console.log("contacts ok");
