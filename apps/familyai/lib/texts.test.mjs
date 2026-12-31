import assert from "node:assert/strict";
import { isMoney, isSecret, placeOf, textsToSend } from "./texts.ts";

// The same cases as the server's tests (backend phone_texts.py): codes never leave the phone, money alerts may.
for (const t of [
  "Your OTP is 482913. Do not share it.",
  "482913 is your verification code for Hubtel",
  "Use code 7731 to confirm your MoMo withdrawal",
  "Your new MoMo PIN is 1234",
  "Your password: 99887766",
  "G-Money: your one-time passcode is 552211",
  "Your WhatsApp code: 123-456",
  "Your verification code is 482 913",
  "Use 482913 to log in to your account",
  "Your login code is K7QF2M",
  "<#> 123-456 is your WhatsApp code",
  "K7QF-2M9X is your sign-in code",
  "Enter 4829 to continue",
  "OTP: 7F3K9Q",
  "482913 to sign in to Hubtel",
]) assert.equal(isSecret(t), true, t);

for (const t of [
  "Payment received for GHS 150.00 from KOFI MENSAH 0244000000. Current Balance: GHS 620.50. Transaction ID: 51234567890.",
  "Cash Out of GHS 200.00 to agent 0551234567 successful. Fee GHS 2.00. Balance GHS 410.50. Ref 8812345678.",
  "Telecel Cash: You have received GHS 75.00 from AMA. Your balance is GHS 90.00.",
  "Never share your PIN with anyone. MTN will never ask for it.",
  "Your ECG prepaid token purchase of GHS 100 was successful.",
  "QGH7TR55XY Confirmed. Ksh 1,500.00 sent to JANE 0712345678. New balance is Ksh 2,300.00.",
  "Payment of GHS 120.00 received. Transaction code: QGH7TR55. Balance GHS 90.00.",
  "Your order AB1234 is ready for pickup.",
  "Meet me at 12 30, use the 200 cedis to buy rice",
  "Use 0244123456 to reach me",
  "The code is ready, call me at 5",
]) assert.equal(isSecret(t), false, t);


const now = Date.now();
const { texts, dropped } = textsToSend([
  { from: "MobileMoney", at: now - 1000, text: "Payment received for GHS 10.00" },
  { from: "Ecobank", at: now, text: "Your OTP is 482913" },
  { from: "Promo", at: now - 500, text: "Win big today" },
  { from: "Bank", at: now - 2000, text: "x".repeat(900) },
], ["promo"]);
assert.deepEqual(texts.map((t) => t.from), ["MobileMoney", "Bank"]);
assert.equal(dropped, 2);
assert.equal(texts[1].text.length, 400);
assert.equal(textsToSend(Array.from({ length: 900 }, (_, i) => ({ from: "B", at: i, text: "alert" })), []).texts.length, 400);

// Money questions: what happened to the person's money stays, adverts go (the shapes real senders use).
for (const t of [
  "Transaction ID: 1234 confirmed from 555. You have received airtime of GHS30.00 from 0500000000 - AMA on 2026-11-04.",
  "Congratulation! You have purchased 1.07 GB @GHs7.00 valid for 7 days",
  "Payment made for GHS 45.00 to ECG. Current Balance: GHS 8.71.",
  "Your account has been debited with GHS 200.00 at SHOPRITE. Avail Bal GHS 1,020.11",
  "GH\u20b5 50.00 sent to KOFI. Fee GH\u20b5 0.50. Enjoy 1% bonus when you dial *110#.",
  "Please send me the GHS 20 I lent you",
]) assert.equal(isMoney(t), true, t);
for (const t of [
  "Don't miss out! Get FREE GHS10 to spend on airtime or data. Simply dial *558#.",
  "Enjoy 3GB for only GHS 3 today! Dial *5959# now and unwrap your deal!",
  "Dial *200# choose option 5 to talk all day for as low as GHs1.50!",
  "Black Friday Special! Get 10GB for just GHS 10. Dial *5959*50# to grab yours now.",
  "I'll be there at 5",
]) assert.equal(isMoney(t), false, t);

// Every text in the dates is gone through, however many adverts came after the payment.
const flood = [{ from: "MoMo", at: 1, text: "You have sent GHS 10.00 to Kofi" },
  ...Array.from({ length: 2000 }, (_, i) => ({ from: "Telecel", at: i + 2, text: "Enjoy 3GB for only GHS 3 today!" }))];
assert.deepEqual(textsToSend(flood, [], true).texts.map((t) => t.from), ["MoMo"]);
const most = textsToSend(Array.from({ length: 800 }, (_, i) => ({ from: "MoMo", at: i, text: `You have paid GHS ${i}` })), [], true);
assert.deepEqual([most.texts.length, most.leftOut], [700, 100]);

assert.deepEqual(placeOf({ title: "x", at: 5, from: "T-CASH" }), { from: "T-CASH", at: 5, within: 0 });
assert.deepEqual(placeOf({ title: "T-CASH, Wed 04 Nov 2026 18:55" }), { from: "T-CASH", at: new Date(2026, 10, 4, 18, 55).getTime(), within: 59999 });
assert.equal(placeOf({ title: "T-CASH, unknown time" }), null);

// Money in any country's texts, and no false alarms from words that look like a currency code.
for (const t of ["You have received KSh500.00 from AMINA. New balance KSh1,250", "Acct debited with NGN 5,000.00", "Rs.250 debited from your account",
  "R150.00 paid to Checkers", "You have paid \u20b9499 to the shop", "Payment of 12,50 EUR received", "Your card was charged CAD 30.10"])
  assert.equal(isMoney(t), true, t);
for (const t of ["We have paid all 5 of them a visit", "Your order was confirmed, try 2 later", "You have received 3 messages"])
  assert.equal(isMoney(t), false, t);

console.log("texts: all passed");
