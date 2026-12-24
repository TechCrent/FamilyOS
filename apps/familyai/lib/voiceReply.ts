// C81: after "Shall I answer, Esi?", is the reply a yes? Anything unclear is a no: nothing private is said.
const NO = /\b(no|nope|don'?t|do not|not now|stop|cancel|never ?mind|leave it)\b/i;
const YES = /\b(yes|yeah|yep|yup|sure|ok(ay)?|go ahead|go on|answer|it'?s me|please|of course|proceed)\b/i;

export function replyIsYes(text: string): boolean {
  const t = text.trim();
  return Boolean(t) && !NO.test(t) && YES.test(t);
}
