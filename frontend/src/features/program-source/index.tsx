import { ArrowRight, BookOpen, Check, ChevronDown, ExternalLink, FileText, FolderOpen, Upload, UploadCloud } from 'lucide-react';
import { useRef, useState, type DragEvent } from 'react';
import { grades, type Grade, type Program } from '../../entities/material';
import { api } from '../../entities/material/api';
import { ErrorNotice, message, Spinner } from '../../shared/ui';

export const programLink = 'https://edsoo.ru/wp-content/uploads/2025/06/01_frp_russkij-yazyk_5-9-klassy_18062025_itog-na-sajt.pdf';

export function ProgramSource({ program, programs, onProgram, onNext, ready }: {
  program: Program | null; programs: Program[]; onProgram: (program: Program) => void; onNext: () => void; ready: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<'file' | 'sample' | null>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState('');
  const [grade, setGrade] = useState<Grade>();
  const [showGrade, setShowGrade] = useState(false);
  const [retryFile, setRetryFile] = useState<File>();

  async function load(kind: 'file' | 'sample', file?: File) {
    if (busy || !ready) return;
    if (kind === 'file' && !file) return;
    setError('');
    setBusy(kind);
    setRetryFile(undefined);
    try {
      if (file && !/\.(pdf|docx|pptx|txt)$/i.test(file.name)) throw new Error('Выберите файл PDF, DOCX, PPTX или TXT.');
      if (file && file.size > 15 * 1024 * 1024) throw new Error('Размер файла должен быть до 15 МБ.');
      onProgram(file ? await api.upload(file, grade) : await api.sample());
    } catch (fault) {
      setError(message(fault));
      if (file) setRetryFile(file);
    } finally { setBusy(null); }
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const [file] = event.dataTransfer.files;
    if (file) void load('file', file);
  }

  return <section className="panel source-panel" aria-labelledby="source-title">
    <div className="panel-heading">
      <span className="heading-icon"><FolderOpen size={22} strokeWidth={1.8} /></span>
      <div><h2 id="source-title">Источник материала</h2><p>Загрузите рабочую программу, чтобы выбрать темы из неё.</p></div>
    </div>
    <div className={dragging ? 'dropzone dragging' : 'dropzone'} onDragOver={(event) => { event.preventDefault(); if (!busy && ready) setDragging(true); }} onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false); }} onDrop={drop}>
      <span className="upload-icon">{busy === 'file' ? <Spinner /> : <UploadCloud size={26} strokeWidth={1.7} />}</span>
      <strong>{busy === 'file' ? 'Извлекаем темы из программы…' : 'Перетащите файл сюда'}</strong>
      <span>PDF, DOCX, PPTX или TXT до 15 МБ</span>
      <button className="button primary upload-button" onClick={() => input.current?.click()} disabled={!ready || Boolean(busy)}><Upload size={17} /> Выбрать файл</button>
      <input ref={input} hidden type="file" accept=".pdf,.docx,.pptx,.txt" aria-label="Загрузить рабочую программу" onChange={(event) => {
        const file = event.target.files?.[0];
        event.target.value = '';
        if (file) void load('file', file);
      }} />
    </div>
    <div className="source-options">
      <button className="text-button" aria-expanded={showGrade} onClick={() => setShowGrade(!showGrade)}>Фрагмент без указания класса? <ChevronDown size={15} className={showGrade ? 'flipped' : ''} /></button>
      {showGrade && <div className="grade-tools"><label>Класс фрагмента<select value={grade ?? ''} onChange={(event) => setGrade(event.target.value ? Number(event.target.value) as Grade : undefined)}><option value="">Определить автоматически</option>{grades.map((value) => <option key={value} value={value}>{value} класс</option>)}</select></label>
        {retryFile && <button className="button secondary" disabled={!grade || Boolean(busy)} onClick={() => void load('file', retryFile)}>Повторить загрузку</button>}</div>}
    </div>
    <ErrorNotice error={error} />
    {program ? <div className="source-selected">
      <span className="mini-icon success"><Check size={19}/></span><div><strong>{program.title}</strong><small>{program.topics.length} тем для выбора</small></div>
    </div> : <div className="sample-row">
      <span className="mini-icon"><BookOpen size={19} strokeWidth={1.8}/></span>
      <div><strong>Федеральная рабочая программа</strong><small>Русский язык · 5–9 классы <a href={programLink} target="_blank" rel="noreferrer" aria-label="Открыть программу на сайте ЕДСОО"><ExternalLink size={12}/></a></small></div>
      <button className="button secondary sample-button" onClick={() => void load('sample')} disabled={!ready || Boolean(busy)}>{busy === 'sample' ? <Spinner /> : 'Взять пример'}</button>
    </div>}
    {programs.length > 0 && <label className="saved-programs"><FileText size={17}/><select aria-label="Ранее загруженные программы" value={program?.id ?? ''} disabled={Boolean(busy)} onChange={(event) => {
      const selected = programs.find((item) => item.id === event.target.value);
      if (selected) { setError(''); onProgram(selected); }
    }}><option value="" disabled>Ранее загруженные программы</option>{programs.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>}
    <div className="panel-actions source-actions"><button className="button primary" disabled={!program || Boolean(busy)} onClick={onNext}>К настройкам <ArrowRight size={17} /></button></div>
  </section>;
}
