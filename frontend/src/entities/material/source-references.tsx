import type { SourceReference } from './index';

function coverageLabel(source: SourceReference) {
  if (source.basis === 'checked') return 'Сверено по тексту';
  if (source.kind === 'textbook') return source.basis === 'excerpt' ? 'Фрагмент издателя' : 'По оглавлению';
  return '';
}

export function SourceReferences({ sources }: { sources: SourceReference[] }) {
  return <ul>{sources.map((source) => {
    const coverage = coverageLabel(source);
    return <li key={`${source.url} ${source.title}`}>
      <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a>
      {coverage && <span className="source-coverage">{coverage}</span>}
    </li>;
  })}</ul>;
}
