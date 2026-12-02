import type {ReactNode} from 'react';

/** A table that may scroll sideways on a narrow screen. It is a named region the keyboard can reach and scroll. */
export function ScrollRegion({label, children}: {label: string; children: ReactNode}) {
  return <div className="table-wrap" role="region" aria-label={label} tabIndex={0}>{children}</div>;
}
