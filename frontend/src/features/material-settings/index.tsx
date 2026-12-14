import { ArrowLeft, BookOpen, ClipboardCheck, ListChecks, PencilLine, Settings2, Sparkles } from 'lucide-react';
import { useId, useState } from 'react';
import { difficulties, generationFocusCount, kinds, taskTypes, type Grade, type Kind, type Mode, type ModelSelections, type Program, type Settings, type SettingsDrafts, type SettingsGroup, type TaskType, type Topic } from '../../entities/material';
import { ErrorNotice, Spinner } from '../../shared/ui';
import { ModelPicker, type ModelCatalogState } from './model-picker';
import { SubtopicPicker, useSubtopics } from './subtopics';

const icons = { theory: BookOpen, practice: PencilLine, independent: ListChecks, test: ClipboardCheck };
const kindOptions = Object.keys(kinds) as Kind[];
const topicLimit = 60;
const optionCounts = (max: number) => Array.from({ length: max }, (_, i) => <option key={i + 1}>{i + 1}</option>);

function TopicPicker({ topics, selected, onChange }: { topics: Topic[]; selected: string[]; onChange: (ids: string[]) => void }) {
  const [query, setQuery] = useState('');
  const [shown, setShown] = useState(6);
  const matches = topics.filter((topic) => topic.title.toLocaleLowerCase('ru').includes(query.toLocaleLowerCase('ru').trim()));

  function toggle(id: string) {
    onChange(selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id]);
  }

  return <fieldset className="field-section"><legend>Темы из программы</legend>
    <p className="field-hint" aria-live="polite">Выбрано тем: {selected.length}{selected.length >= topicLimit && ` из ${topicLimit} доступных в одной генерации`}</p>
    <input type="search" aria-label="Поиск по темам" placeholder="Найти тему" value={query} onChange={(event) => { setQuery(event.target.value); setShown(6); }}/>
    <div className="topics-list">{matches.slice(0, shown).map((topic) => <label className="topic-option" key={topic.id}>
      <input type="checkbox" checked={selected.includes(topic.id)} disabled={selected.length >= topicLimit && !selected.includes(topic.id)} onChange={() => toggle(topic.id)} />
      <span>{topic.title}</span>{topic.page && <small>стр. {topic.page}</small>}
    </label>)}{matches.length === 0 && <p className="field-hint">Темы по запросу не найдены.</p>}</div>
    {matches.length > shown && <button type="button" className="text-button" onClick={() => setShown(matches.length)}>Показать все темы ({matches.length})</button>}
  </fieldset>;
}

type Group = { id: SettingsGroup; label: string; needsTasks: boolean };

function GroupSettings({ group, topics, savedTopics, settings, onChange, subtopics }: {
  group: Group; topics: Topic[]; savedTopics: Topic[]; settings: Settings; onChange: (value: Settings) => void;
  subtopics: ReturnType<typeof useSubtopics> | null;
}) {
  const taskCountHint = useId();
  function update<K extends keyof Settings>(key: K, value: Settings[K]) { onChange({ ...settings, [key]: value }); }
  function chooseTopics(ids: string[]) {
    const subtopicIds = Object.fromEntries(Object.entries(settings.subtopic_ids ?? {}).filter(([id]) => ids.includes(id)));
    onChange({ ...settings, topic_ids: ids, subtopic_ids: subtopicIds });
  }
  function chooseSubtopics(topicId: string, ids: string[]) {
    const subtopicIds = { ...settings.subtopic_ids };
    if (ids.length) subtopicIds[topicId] = ids;
    else delete subtopicIds[topicId];
    update('subtopic_ids', subtopicIds);
  }
  const assessment = group.id !== 'lesson';
  const maxTasks = assessment ? 50 : 15;
  const focusCount = generationFocusCount(settings);
  const insufficientCoverage = group.needsTasks && settings.task_count < focusCount;
  const selectedTopics = settings.topic_ids.flatMap((id) => topics.find((topic) => topic.id === id) ?? []);

  return <fieldset className="settings-group">
    <legend>{group.label}</legend>
    <TopicPicker key={settings.grade} topics={topics} selected={settings.topic_ids} onChange={chooseTopics}/>
    {!!selectedTopics.length && subtopics && <fieldset className="field-section">
      <legend>Подтемы</legend>
      <p className="field-hint">Отметьте нужные подтемы. Если оставить список пустым, материал охватит всю тему.</p>
      <div className="subtopic-groups">{selectedTopics.map((topic) => <SubtopicPicker key={topic.id} topic={topic} lookup={subtopics.lookups[topic.id]} saved={savedTopics.find(({ id }) => id === topic.id)?.subtopics ?? []} selected={settings.subtopic_ids?.[topic.id] ?? []} onChange={(ids) => chooseSubtopics(topic.id, ids)} onRetry={() => subtopics.load(topic.id)}/>)}</div>
    </fieldset>}
    <div className="field-row columns-two">
      <label>Сложность<select value={settings.difficulty} onChange={(event) => update('difficulty', event.target.value as Settings['difficulty'])}>{Object.entries(difficulties).map(([key, title]) => <option key={key} value={key}>{title}</option>)}</select></label>
      {group.needsTasks && <label>{assessment ? 'Заданий на вариант' : 'Количество заданий'}<select value={settings.task_count} aria-invalid={insufficientCoverage || undefined} aria-describedby={insufficientCoverage ? taskCountHint : undefined} onChange={(event) => update('task_count', Number(event.target.value))}>{optionCounts(maxTasks)}</select></label>}
      {assessment && <label>Количество вариантов<select value={settings.variant_count} onChange={(event) => update('variant_count', Number(event.target.value))}>{optionCounts(4)}</select></label>}
      {group.id === 'independent' && <label>Количество самостоятельных<select value={settings.assignment_count} onChange={(event) => update('assignment_count', Number(event.target.value))}>{optionCounts(5)}</select></label>}
    </div>
    {insufficientCoverage && <p className="field-hint" id={taskCountHint} role="status">Минимальное число заданий{assessment ? ' на вариант' : ''} — {focusCount}. На каждую выбранную тему или подтему нужно задание.{focusCount > maxTasks && ` Сократите выбор до ${maxTasks} тем и подтем.`}</p>}
    {group.needsTasks && <fieldset className="field-section"><legend>Типы заданий</legend><div className="type-checks">{(Object.entries(taskTypes) as [TaskType, string][]).map(([type, label]) =>
      <label className="type-check" key={type}><input type="checkbox" checked={settings.task_types.includes(type)} onChange={() => update('task_types', settings.task_types.includes(type) ? settings.task_types.filter((item) => item !== type) : [...settings.task_types, type])}/>{label}</label>)}
    </div>{settings.task_types.length > settings.task_count && <p className="field-hint">Увеличьте число заданий, чтобы включить все выбранные типы.</p>}</fieldset>}
    <label className="notes-label">Дополнительные пожелания<textarea rows={2} maxLength={5000} placeholder="Например, используйте примеры из русских сказок" value={settings.notes} onChange={(event) => update('notes', event.target.value)}/><small>{settings.notes.length} / 5000</small></label>
  </fieldset>;
}

export function MaterialSettings({ program, savedTopics, drafts, selectedKinds, onKindsChange, onChange, onBack, onGenerate, busy, error, mode, canGenerate, modelCatalog, models, onModelChange, onRetryModels }: {
  program: Program; savedTopics: Topic[]; drafts: SettingsDrafts; onChange: (value: SettingsDrafts) => void; onBack: () => void;
  selectedKinds: Kind[]; onKindsChange: (values: Kind[]) => void;
  onGenerate: () => void; busy: boolean; error: string; mode: Mode | null; canGenerate: boolean;
  modelCatalog: ModelCatalogState; models: ModelSelections; onModelChange: (kind: Kind, id: string) => void; onRetryModels: () => void;
}) {
  const { grade, subject } = drafts.lesson;
  const classOptions = [...new Set(program.topics.map((row) => row.grade))].sort((a, b) => a - b);
  const topics = program.topics.filter((topic) => topic.grade === grade);
  const hasTheory = selectedKinds.includes('theory');
  const hasPractice = selectedKinds.includes('practice');
  const groups: Group[] = [];
  if (hasTheory || hasPractice) groups.push({ id: 'lesson', label: hasTheory && hasPractice ? 'Теория и практика' : hasTheory ? 'Теория' : 'Практика', needsTasks: hasPractice });
  if (selectedKinds.includes('independent')) groups.push({ id: 'independent', label: 'Самостоятельная работа', needsTasks: true });
  if (selectedKinds.includes('test')) groups.push({ id: 'test', label: 'Контрольная работа', needsTasks: true });
  const subtopicsEnabled = mode === 'gigachat' || mode === 'yandex';
  const subtopics = useSubtopics(program.id, [...new Set(groups.flatMap(({ id }) => drafts[id].topic_ids))], subtopicsEnabled && !busy);
  const missingTopics = groups.some((group) => !drafts[group.id].topic_ids.length);
  const missingTaskTypes = groups.some((group) => group.needsTasks && !drafts[group.id].task_types.length);
  const invalidTaskCounts = groups.some((group) => {
    const settings = drafts[group.id];
    return group.needsTasks && settings.task_count < Math.max(settings.task_types.length, generationFocusCount(settings));
  });
  const several = selectedKinds.length > 1;

  function chooseKind(kind: Kind) {
    onKindsChange(kindOptions.filter((option) => option === kind ? !selectedKinds.includes(option) : selectedKinds.includes(option)));
  }

  function chooseGrade(grade: Grade) {
    onChange({
      lesson: { ...drafts.lesson, grade, topic_ids: [], subtopic_ids: {} },
      independent: { ...drafts.independent, grade, topic_ids: [], subtopic_ids: {} },
      test: { ...drafts.test, grade, topic_ids: [], subtopic_ids: {} },
    });
  }

  return <form className="panel settings-panel" onSubmit={(event) => { event.preventDefault(); onGenerate(); }}>
    <div className="panel-heading"><span className="heading-icon"><Settings2 size={22} /></span><div><h2>Настройки материала</h2><p>Укажите, что нужно подготовить к уроку.</p></div></div>
    <fieldset disabled={busy} className="settings-fields">
      <div className="field-row columns-two">
        <label>Предмет<select defaultValue={subject}><option value="russian">Русский язык</option></select></label>
        <label>Класс<select value={grade} onChange={(event) => chooseGrade(Number(event.target.value) as Grade)}>{classOptions.map((item) => <option key={item} value={item}>{item} класс</option>)}</select></label>
      </div>
      <fieldset className="field-section"><legend>Типы материалов</legend><p className="field-hint">Каждая тема или подтема обрабатывается отдельно для каждого выбранного типа материала.</p><div className="kind-grid">
        {kindOptions.map((kind) => { const Icon = icons[kind]; return <label className="option-card" key={kind}><input type="checkbox" name="kind" value={kind} checked={selectedKinds.includes(kind)} onChange={() => chooseKind(kind)}/><Icon size={20}/><span><strong>{kinds[kind].label}</strong><small>{kinds[kind].description}</small></span></label>; })}
      </div></fieldset>
      {mode && mode !== 'demo' && !!selectedKinds.length && <ModelPicker state={modelCatalog} selectedKinds={selectedKinds} selections={models} onChange={onModelChange} onRetry={onRetryModels}/>}
      {groups.map((group) => <GroupSettings key={group.id} group={group} topics={topics} savedTopics={savedTopics} settings={drafts[group.id]} subtopics={subtopicsEnabled ? subtopics : null} onChange={(value) => onChange({ ...drafts, [group.id]: value })}/>)}
    </fieldset>
    <ErrorNotice error={error} />
    {!busy && groups.length > 1 && (missingTopics || missingTaskTypes) && <p className="field-hint settings-message">{missingTopics ? 'Выберите темы в каждом разделе.' : 'Отметьте хотя бы один тип заданий в каждом разделе с заданиями.'}</p>}
    {busy && <p className="field-hint settings-message" role="status">Готовим {several ? 'материалы' : 'материал'} по выбранным темам. {hasTheory ? 'Подробный урок по каждой теме может занять несколько минут.' : 'Если заданий много, это может занять несколько минут.'}</p>}
    <div className="panel-actions"><button className="button secondary" type="button" disabled={busy} onClick={onBack}><ArrowLeft size={17}/> Назад</button><button className="button primary" type="submit" disabled={busy || !canGenerate || !selectedKinds.length || missingTopics || missingTaskTypes || invalidTaskCounts}>{busy ? <Spinner/> : <Sparkles size={17}/>} {busy ? 'Готовим' : 'Сгенерировать'} {several ? 'материалы' : 'материал'}</button></div>
  </form>;
}
