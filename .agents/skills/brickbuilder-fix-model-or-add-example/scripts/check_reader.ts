// Read only the exported LDraw text. Never run a submitted guide or model as code.
import { readFileSync } from 'node:fs';
import { LDrawParser } from '../../../../frontend/src/utils/ldrawParser';

const content = readFileSync(0, 'utf8');
const model = LDrawParser.parseLDRContent(content);
const steps = model.steps.map(({ parts, view, direction, buildTogether }) => ({
  count: parts.length,
  root: view?.rootStep,
  nested: Boolean(view?.scope.name),
  attachments: view?.attachments.length,
  direction,
  approach: view?.approach,
  together: Boolean(buildTogether),
}));
const final = model.steps.at(-1)?.cumulativeParts ?? [];
if (final.length !== model.parts.length || final.some((part, i) => part !== model.parts[i])) {
  throw new Error('Final instruction view is incomplete');
}
process.stdout.write(JSON.stringify({ parts: final, steps }));
