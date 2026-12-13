import { Plus, X } from 'lucide-react';
import type { TheoryChapter, TheorySection, TheoryTable } from '../../entities/material';

function Paragraphs({ text }: { text: string }) {
  return <div className="theory-paragraphs">{text.split(/\n\s*\n/).map((part, index) => <p key={index}>{part}</p>)}</div>;
}

export function TheoryTopics({ sections }: { sections: TheorySection[] }) {
  if (sections.length < 2) return null;
  return <nav className="theory-topics" aria-label="Темы урока">
    <strong>Темы урока</strong>
    <ol>{sections.map((section, index) => <li key={index}>
      <button className="text-button" type="button" onClick={() => document.getElementById(`theory-topic-${index}`)?.focus()}>{section.title}</button>
    </li>)}</ol>
  </nav>;
}

export function TheoryView({ section, index }: { section: TheorySection; index: number }) {
  return <article className="theory-section" id={`theory-topic-${index}`} tabIndex={-1} aria-label={section.title}>
    <h4>{section.title}</h4>
    <Paragraphs text={section.body}/>
    {section.chapters?.map((chapter, i) => <div className="theory-part theory-chapter" key={i}>
      <h5>{chapter.title}</h5><Paragraphs text={chapter.body}/>
    </div>)}
    {Boolean(section.rules?.length) && <div className="theory-part"><h5>Правила</h5><ul>{section.rules?.map((rule, index) => <li key={index}>{rule}</li>)}</ul></div>}
    {Boolean(section.examples?.length) && <div className="theory-part"><h5>Разбор примеров</h5><ol className="theory-examples">{section.examples?.map((example, index) => <li key={index}>
      <strong>{example.text}</strong><p>{example.explanation}</p>
    </li>)}</ol></div>}
    {section.tables?.map((table, index) => <div className="theory-part table-scroll" key={index}>
      <table className="theory-table"><caption>{table.title}</caption><thead><tr>{table.headers.map((value, i) => <th scope="col" key={i}>{value}</th>)}</tr></thead>
        <tbody>{table.rows.map((row, i) => <tr key={i}>{row.map((value, j) => <td key={j}>{value}</td>)}</tr>)}</tbody>
      </table>
    </div>)}
    {Boolean(section.exceptions?.length) && <div className="theory-part"><h5>Исключения и частые ошибки</h5><ul>{section.exceptions?.map((exception, index) => <li key={index}>{exception}</li>)}</ul></div>}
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
  const examples = section.examples ?? [];
  const tables = section.tables ?? [];
  function updateChapter(index: number, patch: Partial<TheoryChapter>) {
    onChange({ ...section, chapters: chapters.map((chapter, i) => i === index ? { ...chapter, ...patch } : chapter) });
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
    <label>Правила, по одному на строку<textarea rows={3} value={(section.rules ?? []).join('\n')} onChange={(event) => onChange({ ...section, rules: event.target.value.split('\n') })}/></label>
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
  const guides = sections.filter((section) => section.rules?.length || section.examples?.length).slice(0, 2);
  if (!guides.length) return null;

  return <section className="practice-guide"><h4>Опора перед упражнениями</h4>
    {guides.map((section, index) => <div className="practice-guide-part" key={index}>
      <strong>{section.title}</strong>
      {section.rules?.[0] && <p>{section.rules[0]}</p>}
      {section.examples?.[0] && <p><b>Разбор примера.</b> {section.examples[0].text} {section.examples[0].explanation}</p>}
    </div>)}
  </section>;
}
