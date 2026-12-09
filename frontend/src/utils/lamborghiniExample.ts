// Exact public Brickwith import used by the example viewer.
export const SIAN_GENERATION_ID = '79949ae4-8294-4fe1-91d8-3216ad97f7e9';

const searchNames = [
  'lamborghini', 'lambo', 'mambo', 'sian', 'fkp 37', 'fkp37', '42115',
  'aventador', 'huracan', 'gallardo', 'murcielago', 'diablo', 'countach', 'miura',
  'urus', 'revuelto', 'temerario', 'fenomeno', 'reventon', 'veneno', 'centenario',
  'sesto elemento', 'essenza scv12', 'scv12', 'sc18', 'sc20', 'sc63', 'sc 63',
  'autentica', 'invencible', 'lanzador', 'terzo millennio',
  'asterion', 'estoque', 'egoista', 'jalpa', 'silhouette', 'urraco', 'jarama',
  'espada', 'islero', 'lm002', 'lm 002', '350 gt', '350gt', '350 gtv', '400 gt', '400gt',
  'marzal', 'bravo', 'cheetah', 'athon', 'pregunta', 'cala',
  'canto', 'acosta', 'faena', 'sogna',
  '5 95 zagato', 'concept s', 'v12 vision gt', 'lpi 800', 'lp 400', 'svj', 'sterrato',
];

export function matchesLamborghiniExample(prompt: string): boolean {
  const words = prompt.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  if (!words) return false;
  const phrase = ` ${words} `;
  const lastWord = words.slice(words.lastIndexOf(' ') + 1);
  return searchNames.some(name => phrase.includes(` ${name} `)
    || (lastWord.length >= 4 && name.startsWith(lastWord)));
}
