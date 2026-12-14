import { useEffect, useState } from 'react';
import { generationFocusCount, kinds, makeDrafts, selectedModelId, settingsGroup, type Kind, type Mode, type ModelSelections, type Program, type Project, type RelatedMaterial, type SettingsDrafts, type Topic } from '../../entities/material';
import { api } from '../../entities/material/api';
import { MaterialEditor } from '../../features/material-editor';
import { MaterialSettings } from '../../features/material-settings';
import type { ModelCatalogState } from '../../features/material-settings/model-picker';
import { ProgramSource } from '../../features/program-source';
import { ErrorNotice, message, Spinner } from '../../shared/ui';
import { StepBar, StudioGuide, ToolIntro } from '../../widgets/workspace';

export function StudioPage({ programs, onProgram, project, projectId, onProject, openProject, openRelated, loadingProject, projectError, mode, onUsage, onExported, onDirty, confirmLeave }: {
  programs: Program[]; onProgram: (program: Program) => void; project: Project | null; projectId: string | null;
  onProject: (project: Project) => void; openProject: (project: Project) => void; openRelated: (id: string) => void;
  loadingProject: boolean; projectError: string; mode: Mode | null;
  onUsage: () => void; onExported: () => void; onDirty: (dirty: boolean) => void; confirmLeave: () => boolean;
}) {
  const [program, setProgram] = useState<Program | null>(null);
  const [drafts, setDrafts] = useState<SettingsDrafts | null>(null);
  const [selectedKinds, setSelectedKinds] = useState<Kind[]>(['practice']);
  const [models, setModels] = useState<ModelSelections>({});
  const [modelCatalog, setModelCatalog] = useState<ModelCatalogState>({ status: 'loading' });
  const [modelAttempt, setModelAttempt] = useState(0);
  const [generatedIds, setGeneratedIds] = useState<string[]>([]);
  const [savedTopics, setSavedTopics] = useState<Topic[]>([]);
  const [batch, setBatch] = useState<{ id: string; items: RelatedMaterial[] } | null>(null);
  const [batchError, setBatchError] = useState('');
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const current = projectId ? 2 : step;
  const activeProgram = project ? programs.find((item) => item.id === project.program_id) ?? null : program;
  const batchId = project?.batch_id;
  const related = batch && batch.id === batchId ? batch.items : null;
  const catalog = modelCatalog.status === 'ready' ? modelCatalog.catalog : null;
  const canGenerate = mode === 'demo' || Boolean(catalog?.models.length && selectedKinds.every((kind) =>
    catalog.models.some((model) => model.id === selectedModelId(kind, models, catalog))));

  useEffect(() => {
    if (current !== 1 || !mode || mode === 'demo') return;
    const controller = new AbortController();
    setModelCatalog({ status: 'loading' });
    void api.models(controller.signal).then((value) => {
      if (!controller.signal.aborted) setModelCatalog({ status: 'ready', catalog: value });
    }).catch((fault) => {
      if (!controller.signal.aborted) setModelCatalog({ status: 'error', error: message(fault) });
    });
    return () => controller.abort();
  }, [current, mode, modelAttempt]);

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
      setSavedTopics([]);
    }
    setProgram(source); onProgram(source);
  }

  function selectStep(value: number) {
    if (value === current || busy || (projectId && !confirmLeave())) return;
    if (projectId) {
      setSavedTopics(project?.topics ?? []);
      if (activeProgram && !generatedIds.includes(projectId)) {
        setProgram(activeProgram);
        const previous = project?.settings;
        const initial = makeDrafts(activeProgram, previous?.grade);
        if (previous) {
          initial[settingsGroup(previous.kind)] = previous;
          const previousModel = previous.model_id ?? project?.model?.id;
          setModels((value) => ({ ...value, [previous.kind]: previousModel ?? undefined }));
        }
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
    if (!activeProgram || !drafts || !selectedKinds.length || busy || !canGenerate) return;
    const requests = selectedKinds.map((kind) => ({
      ...drafts[settingsGroup(kind)], kind,
      model_id: mode === 'demo' ? undefined : selectedModelId(kind, models, catalog),
    }));
    if (requests.some((settings) => !settings.topic_ids.length ||
      (settings.kind !== 'theory' && (!settings.task_types.length ||
        settings.task_count < Math.max(settings.task_types.length, generationFocusCount(settings)))))) return;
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
    <ToolIntro compact={current > 0}/>
    <StepBar current={current} reachable={busy ? current : projectId ? 2 : activeProgram ? 1 : 0} onStep={selectStep}/>
    {projectId ? loadingProject ? <div className="panel loading-state"><Spinner/> Открываем материал…</div> : project ? <>
      {related && related.length > 1 && <nav className="panel batch-nav" aria-label="Материалы комплекта">
        <strong>Материалы комплекта</strong>
        <div className="batch-items">{related.map((item) => <button key={item.id} className="button secondary" type="button" title={item.title} aria-current={item.id === project.id ? 'page' : undefined} onClick={() => { if (item.id !== project.id) openRelated(item.id); }}>{kinds[item.kind].label}</button>)}</div>
      </nav>}
      <ErrorNotice error={batchError}/>
      <MaterialEditor key={project.id} project={project} generationMode={mode} onProject={onProject} onAiUsed={onUsage} onExported={onExported} onDirty={onDirty}/>
    </> : <div className="panel loading-state"><ErrorNotice error={projectError || 'Материал не найден.'}/></div> : <div className="studio-grid">
      {current === 1 && activeProgram && drafts ? <MaterialSettings key={activeProgram.id} program={activeProgram} savedTopics={savedTopics} drafts={drafts} selectedKinds={selectedKinds} onKindsChange={setSelectedKinds} onChange={setDrafts} onBack={() => selectStep(0)} onGenerate={() => void generate()} busy={busy} error={error} mode={mode} canGenerate={canGenerate} modelCatalog={modelCatalog} models={models} onModelChange={(kind, id) => setModels((value) => ({ ...value, [kind]: id }))} onRetryModels={() => setModelAttempt((attempt) => attempt + 1)}/> : <ProgramSource program={activeProgram} programs={programs} onProgram={select} onNext={() => selectStep(1)} ready={mode !== null}/>}
      <StudioGuide programTitle={current === 1 ? activeProgram?.title : undefined}/>
    </div>}
  </>;
}
