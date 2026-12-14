const shortWords = new Set([
  'а', 'в', 'во', 'да', 'до', 'за', 'и', 'из', 'к', 'ко', 'ли', 'на', 'над',
  'не', 'ни', 'но', 'о', 'об', 'от', 'по', 'под', 'при', 'с', 'со', 'у',
]);
const closingPunctuation = /[.,;:!?…»”’)]+$/u;
const onlyPunctuation = /^[.,;:!?…»”’)]+$/u;
const terminalPunctuation = /[.!?…»”’)]$/u;
const bindableSpace = /^[ \u00a0\u202f]+$/u;
const nonBreakingSpace = /^[\u00a0\u202f]+$/u;
const shortGroupLimit = 36;

function bindLine(line: string): string {
  const words = [...line.matchAll(/\S+/gu)];
  if (words.length < 2) return line;

  const endOf = (index: number) => words[index].index + words[index][0].length;
  const gaps = words.slice(1).map((word, index) => line.slice(endOf(index), word.index));
  const bound = gaps.map((gap) => nonBreakingSpace.test(gap));
  const bind = (index: number) => {
    if (index >= 0 && index < gaps.length && bindableSpace.test(gaps[index])) bound[index] = true;
  };

  const lexicalWords = words.flatMap(([word], index) => onlyPunctuation.test(word) ? [] : [index]);
  // Keep the last two words on one line, including any punctuation between them.
  for (let index = lexicalWords.at(-2) ?? gaps.length; index < (lexicalWords.at(-1) ?? 0); index++) bind(index);
  for (const [index, [word]] of words.entries()) {
    if (onlyPunctuation.test(word)) bind(index - 1);
    if (/_{2,}/u.test(word)) {
      const next = words[index + 1]?.[0];
      bind(next && !onlyPunctuation.test(next) && !terminalPunctuation.test(word) ? index : index - 1);
    }
  }

  for (let index = gaps.length - 1; index >= 0; index--) {
    const word = words[index][0].replace(/^[«„“‘(]+/u, '').replace(closingPunctuation, '').toLowerCase();
    if (bound[index] || !shortWords.has(word) || !bindableSpace.test(gaps[index])) continue;
    let start = index;
    while (bound[start - 1]) start--;
    let end = index + 1;
    while (bound[end]) end++;
    // Let long groups wrap before a short word instead of forcing an entire clause together.
    if (endOf(end) - words[start].index <= shortGroupLimit) bind(index);
  }

  return words.reduce((result, [word], index) => {
    const gap = gaps[index] ?? '';
    return result + word + (bound[index] ? gap.replaceAll(' ', '\u00a0') : gap);
  }, line.slice(0, words[0].index)) + line.slice(endOf(words.length - 1));
}

export function keepWordsTogether(text: string): string {
  return text.replace(/[^\r\n]+/g, bindLine);
}
