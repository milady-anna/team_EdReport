import { BookOpen, Check, ChevronDown, Download, Eye, FileDown, FileText, History, Pencil, Save, Sparkles } from 'lucide-react';
import { type ReactNode, useEffect, useState } from 'react';
import { asTheoryRule, formatDate, isAssessment, kinds, modelDisplayName, taskTypes, type Audience, type FileFormat, type Kind, type Material, type Mode, type Project, type QualityReview, type Task, type TheorySection, type Version } from '../../entities/material';
import { api } from '../../entities/material/api';
import { SourceReferences } from '../../entities/material/source-references';
import { Dialog, ErrorNotice, message, Spinner } from '../../shared/ui';
import { keepWordsTogether } from '../../shared/ui/typography';
import { MaterialFeedbackPanel } from './feedback';
import { PracticeGuide, PracticeGuideFields, TheoryFields, TheoryTopics, TheoryView } from './theory';

function TaskItem({ task, index, mode, practice, onChange }: { task: Task; index: number; mode: 'preview' | 'edit' | 'answers'; practice: boolean; onChange: (task: Task) => void }) {
  const choices = task.type === 'boolean' ? ['Верно', 'Неверно'] : [...new Set(task.options.map((option) => option.trim()).filter(Boolean))];
  const selectedAnswer = choices.find((choice) => choice.toLocaleLowerCase('ru') === task.answer.trim().toLocaleLowerCase('ru')) ?? '';
  const displayedOptions = task.type === 'boolean' ? choices : task.options;
  return <article className="task-item"><span className="task-index">{index + 1}</span><div className="task-content">
    <div className="task-type">{taskTypes[task.type]}</div>
    {mode === 'edit' ? <div className="edit-fields">
      <label>Задание<textarea rows={2} maxLength={10000} value={task.prompt} onChange={(event) => onChange({ ...task, prompt: event.target.value })}/></label>
      <label>Пример<textarea rows={2} maxLength={10000} value={task.example ?? ''} onChange={(event) => onChange({ ...task, example: event.target.value })}/></label>
      {practice && <label>Подсказка ученику<textarea rows={2} maxLength={2000} value={task.hint ?? ''} onChange={(event) => onChange({ ...task, hint: event.target.value })}/></label>}
      {task.type === 'choice' && <label>Варианты ответа, по одному на строку<textarea rows={Math.min(5, task.options.length + 1)} value={task.options.join('\n')} onChange={(event) => onChange({ ...task, options: event.target.value.split('\n') })}/></label>}
      <label>Правильный ответ{task.type === 'choice' || task.type === 'boolean' ? <select value={selectedAnswer} onChange={(event) => onChange({ ...task, answer: event.target.value })}>
        <option value="" disabled>Выберите правильный ответ</option>{choices.map((choice) => <option key={choice}>{choice}</option>)}
      </select> : <textarea rows={2} value={task.answer} onChange={(event) => onChange({ ...task, answer: event.target.value })}/>}</label>
      <label>Пояснение к ответу<textarea rows={2} value={task.explanation} onChange={(event) => onChange({ ...task, explanation: event.target.value })}/></label>
    </div> : mode === 'answers' ? <><p className="task-prompt"><strong>{keepWordsTogether(task.answer)}</strong></p>{task.explanation && <p className="task-explanation">{keepWordsTogether(task.explanation)}</p>}</> : <>
      <p className="task-prompt"><strong>{keepWordsTogether(task.prompt)}</strong></p>
      {task.example && <div className="task-example"><strong>Пример</strong><p>{keepWordsTogether(task.example)}</p></div>}
      {displayedOptions.length > 0 && <div className="task-option-block"><strong>Варианты ответа</strong><ol className="task-options">{displayedOptions.map((option, i) => <li key={i}>{keepWordsTogether(option)}</li>)}</ol></div>}
      {practice && task.hint && <details className="task-hint"><summary>Подсказка</summary><p>{keepWordsTogether(task.hint)}</p></details>}
      {displayedOptions.length === 0 && <div className={task.type === 'extended' ? 'answer-line long' : 'answer-line'} aria-hidden="true"/>}
    </>}
  </div></article>;
}

function ExportCard({ kind, busy, onDownload, children }: {
  kind: Kind; busy: string; onDownload: (audience: Audience, format: FileFormat) => void; children?: ReactNode;
}) {
  const theory = kind === 'theory';
  const practice = kind === 'practice';
  const audiences: Audience[] = theory ? ['students'] : ['students', 'answers'];
  return <aside className="panel export-panel"><div className="panel-heading compact"><span className="heading-icon"><Download size={20}/></span><div><h2>Скачать материалы</h2><p>Для урока и печати</p></div></div>
    {audiences.map((audience) => {
      const formats: FileFormat[] = ['docx', 'pdf'];
      if (audience === 'students' && (theory || practice)) formats.push('pptx');
      return <div className="export-group" key={audience}>
        <div className="export-group-title"><span className={`mini-icon ${audience === 'answers' ? 'success' : ''}`}><FileText size={17}/></span><div><strong>{audience === 'students' ? (theory ? 'Теория' : 'Лист для учеников') : 'Лист ответов'}</strong><small>{audience === 'students' ? 'Учебный материал' : 'Для преподавателя'}</small></div></div>
        <div className="export-buttons">{formats.map((format) => <button className="button secondary" key={format} disabled={Boolean(busy)} onClick={() => onDownload(audience, format)}>{busy === `${audience}-${format}` ? <Spinner/> : <FileDown size={16}/>} {format.toUpperCase()}</button>)}</div>
        {practice && audience === 'students' && <p className="field-hint">В режиме показа PPTX подсказки и ответы открываются по кнопке.</p>}
      </div>;
    })}
    {children}
  </aside>;
}

function ReviewSummary({ review }: { review: QualityReview }) {
  return <details className="material-basis" open={Boolean(review.issues.length || review.partial)}>
    <summary>{review.issues.length ? `Отчёт о проверке · замечаний ${review.issues.length}` : 'Отчёт о проверке'}</summary>
    <ul>
      {review.checked_sections > 0 && <li>Проверено разделов — {review.checked_sections}</li>}
      {review.checked_tasks > 0 && <li>Проверено заданий — {review.checked_tasks}</li>}
      {review.corrected > 0 && <li>Внесено исправлений — {review.corrected}</li>}
      {review.partial && <li>Проверена часть материала</li>}
    </ul>
    {!!review.issues.length && <ul aria-label="Замечания к материалу">{review.issues.map((issue, index) => <li key={index}>{keepWordsTogether(issue)}</li>)}</ul>}
  </details>;
}

export function MaterialEditor({ project, generationMode, onProject, onAiUsed, onExported, onDirty }: {
  project: Project; generationMode: Mode | null; onProject: (project: Project) => void; onAiUsed: () => void; onExported: () => void; onDirty: (dirty: boolean) => void;
}) {
  const [mode, setMode] = useState<'preview' | 'edit' | 'answers'>('preview');
  const [draft, setDraft] = useState<Material>(project.material);
  const [workIndex, setWorkIndex] = useState(0);
  const [variantIndex, setVariantIndex] = useState(0);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [dialog, setDialog] = useState<'ai' | 'history' | null>(null);
  const [instruction, setInstruction] = useState('');
  const [versions, setVersions] = useState<Version[]>([]);
  const dirty = JSON.stringify(draft) !== JSON.stringify(project.material);
  const theory = project.settings.kind === 'theory';
  const practice = project.settings.kind === 'practice';
  const assessment = isAssessment(project.settings.kind);
  const material = mode === 'edit' ? draft : project.material;
  const focusedTopics = project.topics.filter((topic) => topic.subtopics?.length);
  const sources = material.sources ?? [];
  const work = material.works[workIndex];
  const variant = work?.variants[variantIndex];
  const tasks = assessment ? variant?.tasks ?? [] : material.practice;
  useEffect(() => { onDirty(dirty); return () => onDirty(false); }, [dirty, onDirty]);
  useEffect(() => {
    if (!dirty) return;
    function prevent(event: BeforeUnloadEvent) { event.preventDefault(); }
    window.addEventListener('beforeunload', prevent);
    return () => window.removeEventListener('beforeunload', prevent);
  }, [dirty]);

  function updateTask(index: number, task: Task) {
    setDraft((current) => {
      const next = structuredClone(current);
      if (assessment) next.works[workIndex].variants[variantIndex].tasks[index] = task;
      else next.practice[index] = task;
      return next;
    });
  }

  function updateTheory(index: number, section: TheorySection) {
    setDraft((current) => ({ ...current, theory: current.theory.map((row, i) => i === index ? section : row) }));
  }

  function commit(value: Project) { onProject(value); setDraft(value.material); setWorkIndex(0); setVariantIndex(0); }

  async function save(): Promise<Project> {
    if (!dirty) return project;
    const normalizeOptions = (task: Task) => ({ ...task, options: task.options.map((option) => option.trim()).filter(Boolean) });
    const material = {
      ...draft,
      theory: draft.theory.map((section) => ({
        ...section,
        chapters: section.chapters?.filter((chapter) => chapter.title.trim() || chapter.body.trim()),
        rules: section.rules?.map(asTheoryRule).map(({ text, example, explanation }) => ({
          text: text.trim(), example: example.trim(), explanation: explanation.trim(),
        })).filter(({ text, example, explanation }) => text || example || explanation),
        exceptions: section.exceptions?.map((item) => item.trim()).filter(Boolean),
        examples: section.examples?.filter((item) => item.text.trim() || item.explanation.trim()),
      })),
      practice: draft.practice.map(normalizeOptions), works: draft.works.map((work) => ({
        ...work, variants: work.variants.map((variant) => ({ ...variant, tasks: variant.tasks.map(normalizeOptions) })),
      })),
    };
    const value = await api.save(project.id, material, project.revision);
    commit(value);
    return value;
  }

  async function run(action: string, operation: () => Promise<void>) {
    if (busy) return;
    setError(''); setStatus(''); setBusy(action);
    try { await operation(); } catch (fault) { setError(message(fault)); } finally { setBusy(''); }
  }

  async function exportFile(audience: Audience, format: FileFormat) {
    await run(`${audience}-${format}`, async () => {
      await save();
      await api.download(project.id, audience, format);
      setStatus('Файл готов к скачиванию.');
      onExported();
    });
  }

  function openHistory() {
    setDialog('history'); setVersions([]);
    void run('history', async () => { setVersions(await api.versions(project.id)); });
  }

  return <>
    <div className="studio-grid editor-grid">
      <section className="panel editor-panel" aria-labelledby="editor-title">
        <div className="panel-heading"><span className="heading-icon"><BookOpen size={22}/></span><div><h2 id="editor-title">Редактор материала</h2><p>{kinds[project.settings.kind].label} · Русский язык · {project.settings.grade} класс{project.model?.label && <> · {keepWordsTogether(modelDisplayName(project.model))}</>}</p></div></div>
        {!!(focusedTopics.length || sources.length) && <details className="material-basis">
          <summary>{focusedTopics.length && sources.length ? 'Подтемы и источники' : focusedTopics.length ? 'Выбранные подтемы' : 'Источники материала'}</summary>
          {!!focusedTopics.length && <ul>{focusedTopics.map((topic) => <li key={topic.id}><strong>{keepWordsTogether(topic.title)}</strong><ul>
            {topic.subtopics?.map((item) => <li key={item.id}>{item.textbook && <span className="subtopic-locator">§ {item.textbook.locator}</span>}{keepWordsTogether(item.title)}</li>)}
          </ul></li>)}</ul>}
          {!!sources.length && <SourceReferences sources={sources}/>}
        </details>}
        {!dirty && project.material.quality_review && <ReviewSummary review={project.material.quality_review}/>}
        <div className="editor-toolbar">
          <div className="tabs" aria-label="Режим просмотра">
            <button type="button" className={mode === 'preview' ? 'active' : ''} disabled={Boolean(busy)} onClick={() => setMode('preview')}><Eye size={16}/> <span>Предпросмотр</span></button>
            <button type="button" className={mode === 'edit' ? 'active' : ''} disabled={Boolean(busy)} onClick={() => setMode('edit')}><Pencil size={15}/> <span>Правка</span></button>
            {!theory && <button type="button" className={mode === 'answers' ? 'active' : ''} disabled={Boolean(busy)} onClick={() => setMode('answers')}><Check size={17}/> <span>Ответы</span></button>}
          </div>
          <div className="editor-tools">
            <button className="button secondary" disabled={Boolean(busy) || !generationMode || generationMode === 'unconfigured'} onClick={() => { setError(''); setDialog('ai'); }}><Sparkles size={17}/> {generationMode === 'demo' ? 'Правка в деморежиме' : 'Поправить с ИИ'}</button>
            <button className="icon-button" type="button" title="История версий" aria-label="История версий" disabled={Boolean(busy)} onClick={openHistory}><History size={19}/></button>
          </div>
        </div>
        {dirty && mode !== 'edit' && <p className="field-hint">Предпросмотр показывает сохранённую версию. Сохраните правки, чтобы обновить его.</p>}
        <fieldset disabled={Boolean(busy)} className="editor-sheet">
          {mode === 'edit' ? <label className="edit-title">Название материала<input value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })}/></label> : <h3>{keepWordsTogether(material.title)}</h3>}
          {assessment && <div className="variant-controls">
            {material.works.length > 1 && <label>Работа<select value={workIndex} onChange={(event) => { setWorkIndex(Number(event.target.value)); setVariantIndex(0); }}>{material.works.map((item, index) => <option value={index} key={index}>{item.title}</option>)}</select></label>}
            {work && <label>Вариант<select value={variantIndex} onChange={(event) => setVariantIndex(Number(event.target.value))}>{work.variants.map((item, index) => <option value={index} key={index}>{item.title}</option>)}</select></label>}
          </div>}
          {practice && mode === 'preview' && <PracticeGuide sections={material.theory}/>}
          {practice && mode === 'edit' && <PracticeGuideFields sections={draft.theory} savedSections={project.material.theory} onChange={updateTheory}/>}
          {theory && mode === 'preview' && <TheoryTopics sections={material.theory}/>}
          {theory ? material.theory.map((section, index) => mode === 'edit'
            ? <TheoryFields key={index} section={section} onChange={(value) => updateTheory(index, value)}/>
            : <TheoryView key={index} section={section} index={index}/>)
            : tasks.map((task, index) => <TaskItem key={index} task={task} index={index} mode={mode} practice={practice} onChange={(value) => updateTask(index, value)}/>)}
        </fieldset>
        {mode !== 'edit' && tasks.length > 4 && <a className="text-button editor-top" href="#editor-title" onClick={(event) => { event.preventDefault(); document.getElementById('editor-title')?.scrollIntoView(); }}>К началу материала <ChevronDown size={15} className="flipped"/></a>}
        {!dialog && <ErrorNotice error={error}/>}
        {status && <p className="status-note" role="status"><Check size={16}/>{status}</p>}
        <div className="panel-actions editor-actions">
          <button className="button primary" disabled={!dirty || Boolean(busy)} onClick={() => void run('save', async () => { await save(); setMode('preview'); setStatus('Правки сохранены.'); })}>{busy === 'save' ? <Spinner/> : <Save size={17}/>} Сохранить правки</button>
        </div>
      </section>
      <ExportCard kind={project.settings.kind} busy={busy} onDownload={(audience, format) => void exportFile(audience, format)}>
        <MaterialFeedbackPanel key={`${project.id}:${project.revision}`} materialId={project.id} revision={project.revision} dirty={dirty}/>
      </ExportCard>
    </div>
    {dialog === 'ai' && <Dialog title={generationMode === 'demo' ? 'Правка в деморежиме' : 'Поправить с ИИ'} onClose={() => { if (!busy) { setDialog(null); setError(''); } }}>
      <form className="dialog-body" onSubmit={(event) => { event.preventDefault(); void run('ai', async () => {
        const current = await save();
        try { commit(await api.revise(project.id, instruction.trim(), current.revision)); } finally { onAiUsed(); }
        setMode('preview'); setInstruction(''); setDialog(null); setStatus('Новая версия сохранена.');
      }); }}>
        {project.mode === 'demo' && <p className="field-hint">Доступны пробные правки из подготовленного набора. Например, попросите «Упрости формулировки».</p>}
        <label>Что изменить?<textarea autoFocus maxLength={2000} rows={4} value={instruction} disabled={Boolean(busy)} onChange={(event) => setInstruction(event.target.value)} placeholder="Например, упрости формулировки заданий"/></label>
        <ErrorNotice error={error}/>
        <div className="dialog-actions"><button className="button secondary" type="button" disabled={Boolean(busy)} onClick={() => setDialog(null)}>Отмена</button><button className="button primary" disabled={!instruction.trim() || Boolean(busy)}>{busy ? <Spinner/> : <Sparkles size={17}/>} Применить правку</button></div>
      </form>
    </Dialog>}
    {dialog === 'history' && <Dialog title="История версий" onClose={() => { if (!busy) { setDialog(null); setError(''); } }}>
      <div className="dialog-body">{busy === 'history' && <p className="muted"><Spinner/> Загружаем версии…</p>}{dirty && <p className="field-hint">Сохраните текущие правки перед восстановлением версии.</p>}
        {versions.map((item) => <div className="version-row" key={item.revision}><div><strong>Версия {item.revision}</strong><small>{formatDate(item.updated_at)}</small></div>{item.revision === project.revision ? <span className="pill green">Текущая</span> : <button className="button secondary" disabled={Boolean(busy) || dirty} onClick={() => void run('restore', async () => {
          commit(await api.restore(project.id, item.revision, project.revision)); setMode('preview'); setDialog(null); setStatus('Версия восстановлена.');
        })}>Восстановить</button>}</div>)}
        <ErrorNotice error={error}/>
      </div>
    </Dialog>}
  </>;
}
