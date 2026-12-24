import assert from "node:assert/strict";
import { numberWords, ordinalWords, speechText } from "./speech.ts";

const cases = [
  // Numbers
  [numberWords(0), "zero"],
  [numberWords(7), "seven"],
  [numberWords(42), "forty-two"],
  [numberWords(250), "two hundred and fifty"],
  [numberWords(1500), "one thousand five hundred"],
  [numberWords(2050), "two thousand and fifty"],
  [numberWords(1000000), "one million"],
  [speechText("For the first one, the date was 2024 and it ended at 10:30."), "For the first one, the date was twenty twenty-four and it ended at ten thirty a m."],
  [speechText("In the week of 1\u20138 Nov, you bought 3.3GB on 4 Nov and spent GHS 20."), "In the week of the first to the eighth of November, you bought three point three gigabytes on the fourth of November and spent twenty cedis."],
  [speechText("From 2 to 8 Nov it was 5\u201310 people."), "From the second to the eighth of November it was five to ten people."],
  // Days and months in full
  [speechText("Mon 21 Dec: rent is due."), "Monday the twenty-first of December: rent is due."],
  [speechText("Open Mon\u2013Fri, and Sat 9am."), "Open Monday to Friday, and Saturday nine a m."],
  [speechText("Tue, Wed and Thu are free."), "Tuesday, Wednesday and Thursday are free."],
  [speechText("Paid in Jan and Feb 2027."), "Paid in January and February twenty twenty-seven."],
  [speechText("We sat in the sun. Sun is bright."), "We sat in the sun. Sun is bright."],
  [speechText("Jan\u2013Mar was quiet."), "January to March was quiet."],
  [ordinalWords(1), "first"],
  [ordinalWords(2), "second"],
  [ordinalWords(18), "eighteenth"],
  [ordinalWords(20), "twentieth"],
  [ordinalWords(22), "twenty-second"],
  // What a test phone dropped
  [speechText("Esi's task is due on 18 December at 3:30 pm."), "Esi's task is due on the eighteenth of December at three thirty p m."],
  [speechText("It costs GHS 250, about 20% more, or 1,500 cedis."), "It costs two hundred and fifty cedis, about twenty percent more, or one thousand five hundred cedis."],
  [speechText("Kwame paid $40 on 12/12/2026 via MoMo."), "Kwame paid forty dollars on the twelfth of December twenty twenty-six via momo."],
  [speechText("Visit the 2nd floor, room 4B, e.g. at No. 7."), "Visit the second floor, room four B, for example at number seven."],
  [speechText("FamilyAI said O'Neil's roof isn't done."), "Family A I said O'Neil's roof isn't done."],
  // Money with pesewas and other currencies
  [speechText("KSh 40 and NGN 1,500.50"), "forty shillings and one thousand five hundred naira and fifty kobo"],
  [speechText("₹1 or ZAR 30"), "one rupee or thirty rand"],
  [speechText("$2.01, 5 EUR"), "two dollars and one cent, five euros"],
  [speechText("GH₵12.50 each"), "twelve cedis and fifty pesewas each"],
  [speechText("₵1 left"), "one cedi left"],
  [speechText("£3.05"), "three pounds and five pence"],
  // Times and dates
  [speechText("at 9am"), "at nine a m"],
  [speechText("at 15:00"), "at three p m"],
  [speechText("at 09:00 and 17:30, or 00:00 and 12:00"), "at nine a m and five thirty p m, or midnight and midday"],
  [speechText("at 3:30"), "at three thirty"],
  [speechText("at 7:05 PM"), "at seven oh five p m"],
  [speechText("on 2026-12-18"), "on the eighteenth of December twenty twenty-six"],
  [speechText("by Dec 3rd"), "by December the third"],
  [speechText("1st of March 2027"), "the first of March twenty twenty-seven"],
  // Markdown, links, abbreviations, letters
  [speechText("**Three tasks** are due:\n- Pay rent\n- Fix the roof"), "Three tasks are due: Pay rent. Fix the roof"],
  [speechText("Next steps\n1. Call Esi\n2) Pay GHS 20"), "Next steps. Call Esi. Pay twenty cedis"],
  [speechText("See [the task](familyos://tasks/1) or https://example.com/x"), "See the task or a link"],
  [speechText("Send it by SMS & WhatsApp"), "Send it by S M S and Whats App"],
  [speechText("2.5 km"), "two point five km"],
  [speechText("It's -3 today"), "It's minus three today"],
  [speechText("Built in 2005, renovated since 2019."), "Built in two thousand and five, renovated since twenty nineteen."],
  [speechText("2000 people"), "two thousand people"],
  // The answer that crashed the voice on a test phone
  [speechText("Nothing is due before the week ends on Sunday 20 December. You have no payments due."), "Nothing is due before the week ends on Sunday the twentieth of December. You have no payments due."],
  [speechText("Gathering on Sunday 20 Dec 2026 at 09:00. Song-time-QA is on Monday 21 Dec at 17:00."), "Gathering on Sunday the twentieth of December twenty twenty-six at nine a m. Song-time-Q A is on Monday the twenty-first of December at five p m."],
  [speechText("by Dec. 3"), "by December the third"],
  [speechText("The roof (about GHS 300) isn’t fixed — ask “Kofi”."), "The roof, about three hundred cedis, isn't fixed, ask Kofi."],
  [speechText("Rent is due in 3 days - pay soon"), "Rent is due in three days, pay soon"],
  [speechText("It's 'urgent' and twenty-six days late"), "It's urgent and twenty-six days late"],
];

let failed = 0;
for (const [got, want] of cases) {
  try {
    assert.equal(got, want);
  } catch {
    failed += 1;
    console.error(`FAIL\n  got:  ${got}\n  want: ${want}`);
  }
}
if (failed) {
  console.error(`${failed} of ${cases.length} failed`);
  process.exit(1);
}
console.log(`speech: ${cases.length} passed`);
