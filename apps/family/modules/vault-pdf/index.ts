import { requireOptionalNativeModule } from "expo-modules-core";

type VaultPdf = {
  /** How many pages the PDF at this file:// path has. */
  pageCount(fileUri: string): Promise<number>;
  /** Draws one page (from 0) as a PNG, `width` pixels wide, at `outUri`; gives its size. */
  renderPage(fileUri: string, page: number, width: number, outUri: string): Promise<{ width: number; height: number }>;
};

/**
 * The app's own Android module (android/.../VaultPdfModule.kt), built on Android's PdfRenderer, so
 * decrypted vault PDFs are read inside the app without a third-party viewer. Null on iPhone or on a
 * build made before it existed.
 */
export const VaultPdf = requireOptionalNativeModule<VaultPdf>("VaultPdf");
