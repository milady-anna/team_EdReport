import '@fontsource-variable/manrope';
import './styles.css';
import { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import type { Mode, Program, Project, Usage } from '../entities/material';
import { api } from '../entities/material/api';
import { LibraryPage } from '../pages/library';
import { StudioPage } from '../pages/studio';
import { ErrorNotice, message, Spinner } from '../shared/ui';
import { HelpDialog, Workspace } from '../widgets/workspace';

const readPath = () => window.location.hash.slice(1) || 'studio';

function App() {
  const [path, setPath] = useState(readPath);
  const [studioKey, setStudioKey] = useState(0);
  const [menu, setMenu] = useState(false);
  const [help, setHelp] = useState(false);
  const [mode, setMode] = useState<Mode | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [programs, setPrograms] = useState<Program[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [projectError, setProjectError] = useState('');
  const [startupError, setStartupError] = useState('');
  const [connectionAttempt, setConnectionAttempt] = useState(0);
  const [ready, setReady] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const dirty = useRef(false);
  const knownProject = useRef<Project | null>(null);
  const projectId = path.match(/^material\/([a-zA-Z0-9_-]+)$/)?.[1] ?? null;
  const library = path === 'library';

  const onDirty = useCallback((value: boolean) => { dirty.current = value; }, []);
  const confirmLeave = useCallback(() => !dirty.current || window.confirm('В материале есть несохранённые правки. Покинуть редактор?'), []);
  const updateProject = useCallback((value: Project) => { knownProject.current = value; setProject(value); setRefreshKey((key) => key + 1); }, []);
  const updateUsage = useCallback(() => { void api.usage().then(setUsage).catch(() => undefined); }, []);
  const addProgram = useCallback((value: Program) => { setPrograms((items) => [value, ...items.filter((item) => item.id !== value.id)]); }, []);

  useEffect(() => {
    const onHash = () => { setPath(readPath()); setMenu(false); window.scrollTo(0, 0); };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    let alive = true;
    void api.health().then(async (health) => {
      if (!alive) return;
      setMode(health.mode); setReady(true); updateUsage();
      const items = await api.programs();
      if (alive) setPrograms((current) => [...current, ...items.filter((item) => !current.some((row) => row.id === item.id))]);
    }).catch((error) => { if (alive) { setStartupError(message(error)); setReady(true); } });
    return () => { alive = false; };
  }, [updateUsage, connectionAttempt]);
  useEffect(() => {
    if (!projectId || !ready) return;
    if (knownProject.current?.id === projectId) { setProjectError(''); return; }
    let active = true;
    setProjectError('');
    void api.get(projectId).then((value) => { if (active) updateProject(value); }).catch((error) => { if (active) setProjectError(message(error)); });
    return () => { active = false; };
  }, [projectId, ready, updateProject]);

  function navigate(next: string) {
    if (!confirmLeave()) return;
    if (next === 'studio') setStudioKey((key) => key + 1);
    setMenu(false);
    window.location.hash = next;
    if (next === path) window.scrollTo(0, 0);
  }

  function openProject(value: Project) {
    updateProject(value);
    window.location.hash = `material/${value.id}`;
  }

  const currentProject = project?.id === projectId ? project : null;
  return <Workspace page={library ? 'library' : 'studio'} onNavigate={navigate} onHelp={() => setHelp(true)} mode={mode} usage={usage} menu={menu} setMenu={setMenu}>
    {startupError && <div className="startup-error"><ErrorNotice error={startupError}/><button className="button secondary" onClick={() => { setStartupError(''); setConnectionAttempt((value) => value + 1); }}>Повторить подключение</button></div>}
    {library ? ready && mode ? <LibraryPage navigate={navigate} refreshKey={refreshKey}/> : !startupError && <div className="panel loading-state"><Spinner/> Подключаемся…</div> : <StudioPage key={studioKey} programs={programs} onProgram={addProgram} project={currentProject} projectId={projectId} onProject={updateProject} openProject={openProject} openRelated={(id) => navigate(`material/${id}`)} loadingProject={Boolean(projectId && !currentProject && !projectError)} projectError={projectError} mode={mode} onHelp={() => setHelp(true)} onUsage={updateUsage} onExported={() => setRefreshKey((key) => key + 1)} onDirty={onDirty} confirmLeave={confirmLeave}/>}
    {help && <HelpDialog onClose={() => setHelp(false)}/>}
  </Workspace>;
}

createRoot(document.getElementById('root')!).render(<App/>);
