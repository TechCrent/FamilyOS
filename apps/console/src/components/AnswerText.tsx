import { type ReactNode } from "react";
import { blocksOf, runsOf, type Block } from "@/lib/answerFormat";

const words = (line: string) => runsOf(line).map((r, i) => (r.bold ? <strong key={i}>{r.text}</strong> : r.text));

type Item = Extract<Block, { kind: "item" }>;

/** An answer's words, laid out: headings, lists, bold and tables. */
export function AnswerText({ text }: { text: string }) {
  const out: ReactNode[] = [];
  let items: Item[] = [];
  const list = () => {
    if (!items.length) return;
    const rows = items.map((x, i) => <li key={i} className={x.deep ? "deep" : undefined}>{words(x.text)}</li>);
    const start = parseInt(items[0].mark, 10);
    out.push(Number.isNaN(start) ? <ul key={out.length}>{rows}</ul> : <ol key={out.length} start={start}>{rows}</ol>);
    items = [];
  };
  for (const b of blocksOf(text)) {
    if (b.kind === "item") {
      if (items.length && /^\d/.test(items[0].mark) !== /^\d/.test(b.mark) && !b.deep) list();
      items.push(b);
      continue;
    }
    list();
    if (b.kind !== "table") {
      out.push(b.kind === "heading" ? <h4 key={out.length}>{b.text}</h4> : <p key={out.length}>{words(b.text)}</p>);
    } else {
      const side = (i: number) => (b.numeric[i] ? "num" : undefined);
      out.push(
        <div key={out.length} className="answer-table" tabIndex={0} role="region" aria-label="Table">
          <table>
            <thead><tr>{b.head.map((h, i) => <th key={i} scope="col" className={side(i)}>{words(h)}</th>)}</tr></thead>
            <tbody>
              {b.rows.map((r, k) => (
                <tr key={k} className={b.total && k === b.rows.length - 1 ? "total" : undefined}>
                  {r.map((c, i) => <td key={i} className={side(i)}>{words(c)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
    }
  }
  list();
  return <div className="answer-text">{out}</div>;
}
