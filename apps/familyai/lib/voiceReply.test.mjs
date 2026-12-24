import assert from "node:assert/strict";
import { replyIsYes } from "./voiceReply.ts";

for (const yes of ["yes", "Yes please", "go ahead", "sure", "it's me", "yeah", "okay answer it", "answer"]) {
  assert.equal(replyIsYes(yes), true, yes);
}
for (const no of ["no", "No thanks", "don't", "do not answer", "not now", "stop", "cancel", "never mind", "", "what"]) {
  assert.equal(replyIsYes(no), false, no);
}
console.log("voiceReply ok");
