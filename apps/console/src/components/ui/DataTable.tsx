"use client";

import { Pager, useLocalPages } from "./Pager";

/** A plain table; long ones show 10 rows at a time with page numbers. */
export function DataTable({
  columns,
  rows,
}: {
  columns: { key: string; header: string }[];
  rows: Record<string, string>[];
}) {
  const view = useLocalPages(rows);
  return (
    <>
    <div className="ui-table-wrap">
      <table className="ui-table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key} scope="col">{column.header}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {view.results.map((row, index) => (
            <tr key={row.id || index}>
              {columns.map((column) => (
                <td key={column.key}>{row[column.key]}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    <Pager page={view} onChange={view.setPage} />
    </>
  );
}
