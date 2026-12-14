import { Plus, X } from 'lucide-react';
import { useState } from 'react';
import { asTheoryRule, type TheoryChapter, type TheoryRule, type TheorySection, type TheoryTable } from '../../entities/material';
import { keepWordsTogether } from '../../shared/ui/typography';

function Paragraphs({ text }: { text: string }) {
  return <div className="theory-paragraphs">{text.split(/\n\s*\n/).map((part, index) => <p key={index}>{keepWordsTogether(part)}</p>)}</div>;
}

function RuleCard({ rule }: { rule: TheoryRule }) {
  return <div className="theory-rule">
    <p className="theory-rule-frame">{keepWordsTogether(rule.text)}</p>
    {rule.example && <div className="theory-rule-example">
      <strong>Пример</strong>
      <p>{keepWordsTogether(rule.example)}</p>
      {rule.explanation && <p className="theory-rule-explanation">{keepWordsTogether(rule.explanation)}</p>}
    </div>}
  </div>;
}

export function TheoryTopics({ sections }: { sections: TheorySection[] }) {
  if (sections.length < 2) return null;
  return <nav className="theory-topics" aria-label="Темы урока">
    <strong>Темы урока</strong>
    <ol>{sections.map((section, index) => <li key={index}>
      <button className="text-button" type="button" onClick={() => document.getElementById(`theory-topic-${index}`)?.focus()}>{keepWordsTogether(section.title)}</button>
    </li>)}</ol>
  </nav>;
}

export function TheoryView({ section, index }: { section: TheorySection; index: number }) {
  return <article className="theory-section" id={`theory-topic-${index}`} tabIndex={-1} aria-label={section.title}>
    <h4>{keepWordsTogether(section.title)}</h4>
    <Paragraphs text={section.body}/>
    {section.chapters?.map((chapter, i) => <div className="theory-part theory-chapter" key={i}>
      <h5>{keepWordsTogether(chapter.title)}</h5><Paragraphs text={chapter.body}/>
    </div>)}
    {Boolean(section.rules?.length) && <div className="theory-part">
      <h5>Правила</h5>
      <ol className="theory-rules" role="list">
        {section.rules?.map((rule, index) => <li key={index}><RuleCard rule={asTheoryRule(rule)}/></li>)}
      </ol>
    </div>}
    {Boolean(section.examples?.length) && <div className="theory-part"><h5>Разбор примеров</h5><ol className="theory-examples">{section.examples?.map((example, index) => <li key={index}>
      <strong>{keepWordsTogether(example.text)}</strong><p>{keepWordsTogether(example.explanation)}</p>
    </li>)}</ol></div>}
    {section.tables?.map((table, index) => <div className="theory-part table-scroll" key={index}>
      <table className="theory-table"><caption>{keepWordsTogether(table.title)}</caption><thead><tr>{table.headers.map((value, i) => <th scope="col" key={i}>{keepWordsTogether(value)}</th>)}</tr></thead>
        <tbody>{table.rows.map((row, i) => <tr key={i}>{row.map((value, j) => <td key={j}>{keepWordsTogether(value)}</td>)}</tr>)}</tbody>
      </table>
    </div>)}
    {Boolean(section.exceptions?.length) && <div className="theory-part"><h5>Исключения и частые ошибки</h5><ul>{section.exceptions?.map((exception, index) => <li key={index}>{keepWordsTogether(exception)}</li>)}</ul></div>}
  </article>;
}

function EditTable({ table, index, onChange, onRemove }: { table: TheoryTable; index: number; onChange: (value: TheoryTable) => void; onRemove: () => void }) {
  function updateHeader(value: string, index: number) {
    onChange({ ...table, headers: table.headers.map((header, i) => i === index ? value : header) });
  }
  function updateCell(value: string, rowIndex: number, columnIndex: number) {
    onChange({ ...table, rows: table.rows.map((row, i) => i === rowIndex ? row.map((cell, j) => j === columnIndex ? value : cell) : row) });
  }

  return <fieldset className="theory-edit-group"><legend>Таблица {index + 1}</legend>
    <label>Название таблицы<input maxLength={400} value={table.title} onChange={(event) => onChange({ ...table, title: event.target.value })}/></label>
    <div className="table-scroll"><table className="theory-table editable-table"><thead><tr>{table.headers.map((header, i) => <th key={i} scope="col">
      <input aria-label={`Заголовок столбца ${i + 1}`} maxLength={120} value={header} onChange={(event) => updateHeader(event.target.value, i)}/>
    </th>)}</tr></thead><tbody>{table.rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>
      <textarea aria-label={`Строка ${i + 1}, столбец ${j + 1}`} maxLength={400} rows={2} value={cell} onChange={(event) => updateCell(event.target.value, i, j)}/>
    </td>)}</tr>)}</tbody></table></div>
    <div className="theory-edit-actions">
      <button className="text-button" type="button" disabled={table.rows.length >= 10} onClick={() => onChange({ ...table, rows: [...table.rows, table.headers.map(() => '')] })}>Добавить строку</button>
      {table.rows.length > 1 && <button className="text-button" type="button" onClick={() => onChange({ ...table, rows: table.rows.slice(0, -1) })}>Удалить последнюю строку</button>}
      {table.headers.length < 4 && <button className="text-button" type="button" onClick={() => onChange({ ...table, headers: [...table.headers, ''], rows: table.rows.map((row) => [...row, '']) })}>Добавить столбец</button>}
      {table.headers.length > 2 && <button className="text-button" type="button" onClick={() => onChange({ ...table, headers: table.headers.slice(0, -1), rows: table.rows.map((row) => row.slice(0, -1)) })}>Удалить последний столбец</button>}
      <button className="text-button" type="button" onClick={onRemove}><X size={15}/> Удалить таблицу</button>
    </div>
  </fieldset>;
}

export function TheoryFields({ section, onChange }: { section: TheorySection; onChange: (value: TheorySection) => void }) {
  const chapters = section.chapters ?? [];
  const rules = (section.rules ?? []).map(asTheoryRule);
  const examples = section.examples ?? [];
  const tables = section.tables ?? [];
  function updateChapter(index: number, patch: Partial<TheoryChapter>) {
    onChange({ ...section, chapters: chapters.map((chapter, i) => i === index ? { ...chapter, ...patch } : chapter) });
  }
  function updateRule(index: number, patch: Partial<TheoryRule>) {
    onChange({ ...section, rules: rules.map((rule, i) => i === index ? { ...rule, ...patch } : rule) });
  }
  return <article className="theory-section edit-fields">
    <label>Заголовок раздела<input maxLength={400} value={section.title} onChange={(event) => onChange({ ...section, title: event.target.value })}/></label>
    <label>Введение в тему<textarea rows={6} maxLength={20000} value={section.body} onChange={(event) => onChange({ ...section, body: event.target.value })}/></label>
    {chapters.map((chapter, index) => <fieldset className="theory-edit-group" key={index}><legend>Подраздел {index + 1}</legend>
      <label>Заголовок подраздела<input maxLength={160} value={chapter.title} onChange={(event) => updateChapter(index, { title: event.target.value })}/></label>
      <label>Объяснение<textarea rows={6} maxLength={6000} value={chapter.body} onChange={(event) => updateChapter(index, { body: event.target.value })}/></label>
      <button className="text-button" type="button" onClick={() => onChange({ ...section, chapters: chapters.filter((_, i) => i !== index) })}><X size={15}/> Удалить подраздел</button>
    </fieldset>)}
    <button className="text-button" type="button" disabled={chapters.length >= 8} onClick={() => onChange({ ...section, chapters: [...chapters, { title: '', body: '' }] })}><Plus size={16}/> Добавить подраздел</button>
    {rules.map((rule, index) => <fieldset className="theory-edit-group theory-rule-edit" key={index}><legend>Правило {index + 1}</legend>
      <label>Текст правила<textarea rows={3} maxLength={2000} value={rule.text} onChange={(event) => updateRule(index, { text: event.target.value })}/></label>
      <label>Пример к правилу<textarea rows={2} maxLength={1500} value={rule.example} onChange={(event) => updateRule(index, { example: event.target.value })}/></label>
      <label>Разбор примера<textarea rows={3} maxLength={2500} value={rule.explanation} onChange={(event) => updateRule(index, { explanation: event.target.value })}/></label>
      <button className="text-button" type="button" onClick={() => onChange({ ...section, rules: rules.filter((_, i) => i !== index) })}><X size={15}/> Удалить правило</button>
    </fieldset>)}
    <button className="text-button" type="button" disabled={rules.length >= 12} onClick={() => onChange({ ...section, rules: [...rules, asTheoryRule('')] })}><Plus size={16}/> Добавить правило</button>
    {examples.map((example, index) => <fieldset className="theory-edit-group" key={index}><legend>Пример {index + 1}</legend>
      <label>Текст примера<textarea rows={2} maxLength={1500} value={example.text} onChange={(event) => onChange({ ...section, examples: examples.map((row, i) => i === index ? { ...row, text: event.target.value } : row) })}/></label>
      <label>Разбор<textarea rows={3} maxLength={2500} value={example.explanation} onChange={(event) => onChange({ ...section, examples: examples.map((row, i) => i === index ? { ...row, explanation: event.target.value } : row) })}/></label>
      <button className="text-button" type="button" onClick={() => onChange({ ...section, examples: examples.filter((_, i) => i !== index) })}><X size={15}/> Удалить пример</button>
    </fieldset>)}
    <button className="text-button" type="button" disabled={examples.length >= 12} onClick={() => onChange({ ...section, examples: [...examples, { text: '', explanation: '' }] })}><Plus size={16}/> Добавить пример</button>
    {tables.map((table, index) => <EditTable key={index} table={table} index={index} onChange={(value) => onChange({ ...section, tables: tables.map((row, i) => i === index ? value : row) })} onRemove={() => onChange({ ...section, tables: tables.filter((_, i) => i !== index) })}/>)}
    <button className="text-button" type="button" disabled={tables.length >= 3} onClick={() => onChange({ ...section, tables: [...tables, { title: '', headers: ['Правило', 'Пример'], rows: [['', '']] }] })}><Plus size={16}/> Добавить таблицу</button>
    <label>Исключения и частые ошибки, по одному на строку<textarea rows={3} value={(section.exceptions ?? []).join('\n')} onChange={(event) => onChange({ ...section, exceptions: event.target.value.split('\n') })}/></label>
  </article>;
}

export function PracticeGuide({ sections }: { sections: TheorySection[] }) {
  const guides = sections.filter((section) => section.rules?.length || section.examples?.length);
  if (!guides.length) return null;

  return <section className="practice-guide" aria-labelledby="practice-guide-heading"><h4 id="practice-guide-heading">Опора перед упражнениями</h4>
    {guides.map((section, index) => {
      const rule = section.rules?.length ? asTheoryRule(section.rules[0]) : null;
      const additional = section.examples?.[0];
      const content = <>
        {rule && <RuleCard rule={rule}/>}
        {!rule?.example && additional && <p><b>Разбор примера.</b> {keepWordsTogether(`${additional.text} ${additional.explanation}`)}</p>}
      </>;
      const title = keepWordsTogether(section.title);
      if (guides.length === 1) return <div className="practice-guide-part" key={index}><strong>{title}</strong>{content}</div>;
      return <details className="practice-guide-part material-basis" key={index} open={index === 0 || undefined}>
        <summary>{title}</summary>{content}
      </details>;
    })}
  </section>;
}

export function PracticeGuideFields({ sections, savedSections, onChange }: {
  sections: TheorySection[]; savedSections: TheorySection[]; onChange: (index: number, value: TheorySection) => void;
}) {
  const [selected, setSelected] = useState(0);
  const index = Math.min(selected, Math.max(0, sections.length - 1));
  const section = sections[index];
  if (!section) return null;

  const rules = section.rules ?? [];
  const rule = asTheoryRule(rules[0] ?? '');
  const saved = savedSections[index];
  const savedRule = asTheoryRule(saved?.rules?.[0] ?? '');
  const usesFallback = !savedRule.text || (!savedRule.example && Boolean(saved?.examples?.length));
  const examples = section.examples ?? [];
  const example = usesFallback ? examples[0] : { text: rule.example, explanation: rule.explanation };

  function updateRule(patch: Partial<TheoryRule>) {
    onChange(index, { ...section, rules: [{ ...rule, ...patch }, ...rules.slice(1)] });
  }

  function updateExample(field: 'text' | 'explanation', value: string) {
    if (usesFallback) {
      const firstExample = examples[0] ?? { text: '', explanation: '' };
      onChange(index, { ...section, examples: [{ ...firstExample, [field]: value }, ...examples.slice(1)] });
    } else {
      updateRule(field === 'text' ? { example: value } : { explanation: value });
    }
  }

  return <section className="practice-guide" aria-labelledby="practice-guide-heading"><h4 id="practice-guide-heading">Опора перед упражнениями</h4>
    <div className="edit-fields">
      {sections.length > 1 && <label>Тема опоры<select value={index} onChange={(event) => setSelected(Number(event.target.value))}>
        {sections.map((entry, i) => <option value={i} key={i}>{entry.title || `Тема ${i + 1}`}</option>)}
      </select></label>}
      <label>Заголовок раздела<input maxLength={400} value={section.title} onChange={(event) => onChange(index, { ...section, title: event.target.value })}/></label>
      <label>Текст правила<textarea rows={3} maxLength={2000} value={rule.text} onChange={(event) => updateRule({ text: event.target.value })}/></label>
      <label>Пример<textarea rows={2} maxLength={1500} value={example?.text ?? ''} onChange={(event) => updateExample('text', event.target.value)}/></label>
      <label>Пояснение к примеру<textarea rows={3} maxLength={2500} value={example?.explanation ?? ''} onChange={(event) => updateExample('explanation', event.target.value)}/></label>
    </div>
  </section>;
}
