import React from 'react';

export function FreestandingNotice({ content }: { content?: string | null }) {
  if (!content || !/^0 !BRICKBUILDER TIPPING_RISK[ \t]*\r?$/m.test(content)) return null;
  return (
    <p role="status" className="mb-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-950">
      It was detected that this model may not stand on its own.
    </p>
  );
}
