/** A browser records voice notes in its own format: the name has to say which, or the server refuses the file. */
const VOICE: [RegExp, string][] = [[/webm/, "webm"], [/ogg/, "ogg"], [/mp4|aac|m4a/, "m4a"]];

/** The photo editor draws PNG here whatever it was asked for. The server checks a file is what its name says, and a photo
 *  is far smaller as a JPEG. */
async function asJpeg(picture: Blob): Promise<Blob> {
  const bitmap = await createImageBitmap(picture);
  const canvas = document.createElement("canvas");
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  const pen = canvas.getContext("2d");
  if (!pen) throw new Error("This browser couldn't prepare the photo.");
  pen.fillStyle = "#fff";
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.drawImage(bitmap, 0, 0);
  bitmap.close();
  return new Promise((done, failed) => canvas.toBlob((b) => (b ? done(b) : failed(new Error("This browser couldn't prepare the photo."))), "image/jpeg", 0.88));
}

export async function appendFile(form: FormData, field: string, file: { uri: string; name: string; type: string }): Promise<void> {
  const chosen = await (await fetch(file.uri)).blob();
  const data = file.type === "image/jpeg" && chosen.type.startsWith("image/") && chosen.type !== "image/jpeg" ? await asJpeg(chosen) : chosen;
  const kind = data.type || file.type;
  const ending = file.type.startsWith("audio/") ? VOICE.find(([test]) => test.test(kind))?.[1] : undefined;
  const name = ending ? file.name.replace(/\.[^.]+$/, `.${ending}`) : file.name;
  form.append(field, new Blob([data], { type: (kind || "application/octet-stream").split(";")[0] }), name);
}
