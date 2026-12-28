/** Puts a chosen file into an upload. A phone sends it by its address; a browser version is in formFile.web.ts. */
export async function appendFile(form: FormData, field: string, file: { uri: string; name: string; type: string }): Promise<void> {
  form.append(field, file as unknown as Blob);
}
