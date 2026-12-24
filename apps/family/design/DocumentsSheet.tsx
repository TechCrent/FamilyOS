import { RecordDocuments } from "./RecordDocuments";
import { Sheet } from "./ui";

/** A record's Documents in a sheet, for records without a page of their own (money requests, loans, claims). */
export function DocumentsSheet({ record, onClose }: { record: { type: string; id: string; title: string } | null; onClose: () => void }) {
  return (
    <Sheet open={record !== null} title={record?.title || "Documents"} onClose={onClose}>
      {record ? <RecordDocuments recordType={record.type} recordId={record.id} forbiddenNote="You can't see the documents on this." /> : null}
    </Sheet>
  );
}
