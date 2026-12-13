import { useEffect, useState } from 'react';
import { kinds, makeDrafts, settingsGroup, type Kind, type Mode, type Program, type Project, type RelatedMaterial, type SettingsDrafts } from '../../entities/material';
import { api } from '../../entities/material/api';
import { MaterialEditor } from '../../features/material-editor';
import { MaterialSettings } from '../../features/material-settings';
import { ProgramSource } from '../../features/program-source';
import { ErrorNotice, message, Spinner } from '../../shared/ui';
import { Hero, StepBar, StudioGuide } from '../../widgets/workspace';

export function StudioPage({ programs, onProgram, project, projectId, onProject, openProject, openRelated, loadingProject, projectError, mode, onHelp, onUsage, onExported, onDirty, confirmLeave }: {
  programs: Program[]; onProgram: (program: Program) => void; project: Project | null; projectId: string | null;
  onProject: (project: Project) => void; openProject: (project: Project) => void; openRelated: (id: string) => void;
  loadingProject: boolean; projectError: string; mode: Mode | null;
  onHelp: () => void; onUsage: () => void; onExported: () => void; onDirty: (dirty: boolean) => void; confirmLeave: () => boolean;
}) {
  const [program, setProgram] = useState<Program | null>(null);
  const [drafts, setDrafts] = useState<SettingsDrafts | null>(null);
  const [selectedKinds, setSelectedKinds] = useState<Kind[]>(['practice']);
  const [generatedIds, setGeneratedIds] = useState<string[]>([]);
  const [batch, setBatch] = useState<{ id: string; items: RelatedMaterial[] } | null>(null);
  const [batchError, setBatchError] = useState('');
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const current = projectId ? 2 : step;
  const activeProgram = project ? programs.find((item) => item.id === project.program_id) ?? null : program;
  const batchId = project?.batch_id;
  const related = batch && batch.id === batchId ? batch.items : null;

  useEffect(() => {
    setBatchError('');
    if (!batchId || !projectId || related) return;
    let active = true;
    void api.related(projectId).then((items) => {
      if (active) setBatch({ id: batchId, items });
    }).catch((fault) => { if (active) setBatchError(message(fault)); });
    return () => { active = false; };
  }, [batchId, projectId, related]);

  function select(source: Program) {
    if (program?.id !== source.id) {
      setDrafts(makeDrafts(source));
      setSelectedKinds(['practice']);
      setGeneratedIds([]);
    }
    setProgram(source); onProgram(source);
  }

  function selectStep(value: number) {
    if (value === current || busy || (projectId && !confirmLeave())) return;
    if (projectId) {
      if (activeProgram && !generatedIds.includes(projectId)) {
        setProgram(activeProgram);
        const previous = project?.settings;
        const initial = makeDrafts(activeProgram, previous?.grade);
        if (previous) initial[settingsGroup(previous.kind)] = previous;
        setDrafts(initial);
        setSelectedKinds([previous?.kind ?? 'practice']);
      }
      window.history.replaceState(null, '', '#studio');
      window.dispatchEvent(new Event('hashchange'));
    }
    setStep(activeProgram ? value : 0);
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  async function generate() {
    if (!activeProgram || !drafts || !selectedKinds.length || busy) return;
    const requests = selectedKinds.map((kind) => ({ ...drafts[settingsGroup(kind)], kind }));
    if (requests.some((settings) => !settings.topic_ids.length ||
      (settings.kind !== 'theory' && (!settings.task_types.length || settings.task_types.length > settings.task_count)))) return;
    setBusy(true); setError('');
    try {
      if (requests.length === 1) {
        const created = await api.generate(activeProgram.id, requests[0]);
        setGeneratedIds([created.id]);
        openProject(created);
      } else {
        const created = await api.generateBatch(activeProgram.id, requests);
        const [first] = created;
        if (!first?.batch_id) throw new Error('Не удалось открыть комплект материалов. Проверьте раздел «Мои материалы».');
        setGeneratedIds(created.map((item) => item.id));
        setBatch({ id: first.batch_id, items: created.map((item) => ({ id: item.id, kind: item.settings.kind, title: item.material.title })) });
        openProject(first);
      }
    }
    catch (fault) { setError(message(fault)); }
    finally { setBusy(false); onUsage(); }
  }

  return <>
    <Hero compact={current > 0}/>
    <StepBar current={current} reachable={busy ? current : projectId ? 2 : activeProgram ? 1 : 0} onStep={selectStep}/>
    {projectId ? loadingProject ? <div className="panel loading-state"><Spinner/> Открываем материал…</div> : project ? <>
      {related && related.length > 1 && <nav className="panel batch-nav" aria-label="Материалы комплекта">
        <strong>Материалы комплекта</strong>
        <div className="batch-items">{related.map((item) => <button key={item.id} className="button secondary" type="button" title={item.title} aria-current={item.id === project.id ? 'page' : undefined} onClick={() => { if (item.id !== project.id) openRelated(item.id); }}>{kinds[item.kind].label}</button>)}</div>
      </nav>}
      <ErrorNotice error={batchError}/>
      <MaterialEditor key={project.id} project={project} generationMode={mode} onProject={onProject} onAiUsed={onUsage} onExported={onExported} onDirty={onDirty}/>
    </> : <div className="panel loading-state"><ErrorNotice error={projectError || 'Материал не найден.'}/></div> : <div className="studio-grid">
      {current === 1 && activeProgram && drafts ? <MaterialSettings program={activeProgram} drafts={drafts} selectedKinds={selectedKinds} onKindsChange={setSelectedKinds} onChange={setDrafts} onBack={() => selectStep(0)} onGenerate={() => void generate()} busy={busy} error={error} mode={mode} canGenerate={mode === 'demo' || mode === 'gigachat'}/> : <ProgramSource program={activeProgram} programs={programs} onProgram={select} onNext={() => selectStep(1)} ready={mode !== null}/>}
      <StudioGuide onHelp={onHelp}/>
    </div>}
  </>;
}
