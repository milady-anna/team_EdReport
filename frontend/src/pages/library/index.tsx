import { ArrowRight, BookOpen, Clock3, Download, FileText, FolderOpen, Plus } from 'lucide-react';
import { useEffect, useState } from 'react';
import { formatDate, kinds, type Project, type Statistics } from '../../entities/material';
import { api } from '../../entities/material/api';
import { ErrorNotice, message, Spinner } from '../../shared/ui';
import { keepWordsTogether } from '../../shared/ui/typography';

export function LibraryPage({ navigate, refreshKey }: { navigate: (path: string) => void; refreshKey: number }) {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [stats, setStats] = useState<Statistics | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    void api.list().then((items) => { if (alive) setProjects(items); }).catch((fault) => { if (alive) setError(message(fault)); });
    void api.statistics().then((value) => { if (alive) setStats(value); }).catch(() => undefined);
    return () => { alive = false; };
  }, [refreshKey]);
  const cards = stats && [[BookOpen, 'Программы', stats.programs], [FileText, 'Материалы', stats.materials], [Clock3, 'Версии', stats.versions], [Download, 'Скачивания', stats.exports]] as const;
  return <>
    <div className="library-title"><div><h1>Мои материалы</h1><p>Откройте сохранённую раздатку, чтобы доработать её или скачать заново.</p></div><button className="button primary" onClick={() => navigate('studio')}><Plus size={18}/> Новый материал</button></div>
    {cards && <div className="stats-grid">{cards.map(([Icon, title, count]) => <div className="panel stat-card" key={title}><span className="heading-icon"><Icon size={20}/></span><div><strong>{count}</strong><small>{title}</small></div></div>)}</div>}
    <div className="panel library-panel"><div className="panel-heading"><span className="heading-icon"><FolderOpen size={22}/></span><div><h2>Сохранённые материалы</h2><p>Черновики и их версии доступны в этом браузере.</p></div></div>
      <ErrorNotice error={error}/>
      {!projects && !error && <div className="empty-library"><Spinner/> Загружаем список…</div>}
      {projects?.length === 0 && <div className="empty-library"><FileText size={28}/><strong>Здесь появятся ваши материалы</strong><button className="button secondary" onClick={() => navigate('studio')}>Создать материал <ArrowRight size={16}/></button></div>}
      {projects?.map((project) => <button className="library-row" key={project.id} onClick={() => navigate(`material/${project.id}`)}><span className="mini-icon"><FileText size={19}/></span><span><strong>{keepWordsTogether(project.material.title)}</strong><small>{kinds[project.settings.kind].label} · {project.settings.grade} класс · {formatDate(project.updated_at)}</small></span><ArrowRight size={18}/></button>)}
    </div>
  </>;
}
