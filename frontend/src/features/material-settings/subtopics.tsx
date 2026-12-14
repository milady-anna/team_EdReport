import { useCallback, useEffect, useRef, useState } from 'react';
import { type Subtopic, type SubtopicSuggestions, type Topic } from '../../entities/material';
import { api } from '../../entities/material/api';
import { SourceReferences } from '../../entities/material/source-references';
import { ErrorNotice, message, Spinner } from '../../shared/ui';

type Lookup = { status: 'loading' } | { status: 'ready'; result: SubtopicSuggestions } | { status: 'error'; error: string };
const subtopicLimit = 12;

export function useSubtopics(programId: string, activeTopicIds: string[], enabled: boolean) {
  const [lookups, setLookups] = useState<Record<string, Lookup>>({});
  const inFlight = useRef(new Set<string>());

  const load = useCallback((topicId: string) => {
    if (inFlight.current.has(topicId)) return;
    inFlight.current.add(topicId);
    setLookups((current) => ({ ...current, [topicId]: { status: 'loading' } }));
    void api.subtopics(programId, topicId).finally(() => inFlight.current.delete(topicId)).then((result) => {
      setLookups((current) => ({ ...current, [topicId]: { status: 'ready', result } }));
    }).catch((fault) => {
      setLookups((current) => ({ ...current, [topicId]: { status: 'error', error: message(fault) } }));
    });
  }, [programId]);

  useEffect(() => {
    if (!enabled || inFlight.current.size || Object.values(lookups).some((lookup) => lookup.status === 'loading')) return;
    const next = activeTopicIds.find((id) => !lookups[id]);
    if (next) load(next);
  }, [activeTopicIds, enabled, load, lookups]);

  return { lookups, load };
}

export function SubtopicPicker({ topic, lookup, saved, selected, onChange, onRetry }: {
  topic: Topic; lookup?: Lookup; saved: Subtopic[]; selected: string[]; onChange: (ids: string[]) => void; onRetry: () => void;
}) {
  const result = lookup?.status === 'ready' ? lookup.result : null;
  const current = result?.subtopics ?? [];
  const restored = saved.filter((item) => selected.includes(item.id) && !current.some(({ id }) => id === item.id));
  const options = [...restored, ...current];
  const hasTextbook = result?.sources.some((source) => source.kind === 'textbook');

  return <fieldset className="subtopic-panel">
    <legend>{topic.title}</legend>
    {(!lookup || lookup.status === 'loading') && <p className="field-hint subtopic-loading" role="status"><Spinner/> {lookup ? 'Подбираем подтемы…' : 'Подбор подтем в очереди…'}</p>}
    {lookup?.status === 'error' && <><ErrorNotice error={lookup.error}/><button type="button" className="text-button" onClick={onRetry}>Повторить подбор подтем</button></>}
    {result && <p className="subtopic-origin">{result.origin === 'textbook' ? 'Подтемы из учебника Ладыженской' : 'Подтемы, предложенные ИИ'}</p>}
    {(result || !!selected.length) &&
      <div className="subtopic-status">
        <p className="field-hint" aria-live="polite">{selected.length ? `Выбрано подтем: ${selected.length}` : 'Выбрана вся тема'}</p>
        {!!selected.length && <button type="button" className="text-button" onClick={() => onChange([])}>Выбрать всю тему</button>}
      </div>}
    {!!options.length && <div className="subtopic-list">
      {options.map((item) => {
        const checked = selected.includes(item.id);
        return <label className="topic-option subtopic-option" key={item.id}>
          <input type="checkbox" checked={checked} disabled={!checked && selected.length >= subtopicLimit} onChange={() => onChange(checked ? selected.filter((id) => id !== item.id) : [...selected, item.id])}/>
          <span><strong>{item.textbook && <span className="subtopic-locator">§ {item.textbook.locator}</span>}{item.title}</strong>
            <small>{restored.includes(item) ? 'Сохранённая подтема · ' : ''}{item.description}</small></span>
        </label>;
      })}
    </div>}
    {!!result?.sources.length && <details className="subtopic-references">
      <summary>{hasTextbook ? 'Параграфы учебника и источники' : 'Источники для подбора'}</summary>
      <SourceReferences sources={result.sources}/>
    </details>}
  </fieldset>;
}
