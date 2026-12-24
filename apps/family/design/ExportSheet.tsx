import { FileSpreadsheet, FileText } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { keepExport, type ExportFile } from "@/lib/exportFile";
import { useSession } from "@/lib/session";
import { ActionSheet, useToast } from "./ui";

/** Choose CSV or PDF for an export (A9, X.3), then keep it on the phone. `path` may already carry a query. */
export function ExportSheet({ open, title, path, onClose }: { open: boolean; title: string; path: string; onClose: () => void }) {
  const { call } = useSession();
  const toast = useToast();

  async function run(format: "csv" | "pdf") {
    try {
      toast("Making the file…");
      const file = await call<ExportFile>(`${path}${path.includes("?") ? "&" : "?"}file=${format}`);
      const where = await keepExport(file);
      if (where && where !== "shared") toast(`Saved: ${file.filename}`);
    } catch (err) {
      toast(errorText(err, "Couldn't make the file. Try again."));
    }
  }

  return (
    <ActionSheet open={open} title={title} onClose={onClose} actions={[
      { label: "Spreadsheet (CSV)", icon: FileSpreadsheet, onPress: () => void run("csv") },
      { label: "PDF", icon: FileText, onPress: () => void run("pdf") },
    ]} />
  );
}
