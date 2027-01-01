/** Whether the browser's passkey prompt is open. It takes the focus from the page, which isn't the same as leaving it. */
let open = 0;
export const askingPasskey = () => open > 0;
export async function whileAsking<T>(ask: () => Promise<T>): Promise<T> {
  open += 1;
  try {
    return await ask();
  } finally {
    // The focus comes back a moment after the answer.
    setTimeout(() => { open -= 1; }, 500);
  }
}
