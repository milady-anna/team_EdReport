import { ArrowDownToLine, ArrowUpRight, BookOpen, Check, ChevronRight, CircleHelp, ClipboardCheck, FileStack, FlaskConical, FolderOpen, LayoutGrid, ListChecks, Menu, PencilLine, X } from 'lucide-react';
import { useEffect, useRef, type ReactNode } from 'react';
import type { Mode, Usage } from '../../entities/material';
import { Dialog } from '../../shared/ui';
import './workspace.css';

const experimentsUrl = 'https://exp-space.ru/';

const steps = [
  { title: 'Программа', detail: 'Рабочая программа ФГОС' },
  { title: 'Настройка', detail: 'Темы и параметры' },
  { title: 'Материал', detail: 'Редактор и экспорт' },
];

export function Workspace({ page, onNavigate, onHelp, usage, mode, children, menu, setMenu }: {
  page: 'studio' | 'library'; onNavigate: (path: string) => void; onHelp: () => void; usage: Usage | null;
  mode: Mode | null; children: ReactNode; menu: boolean; setMenu: (value: boolean) => void;
}) {
  const menuButton = useRef<HTMLButtonElement>(null);
  const catalogLink = useRef<HTMLAnchorElement>(null);

  useEffect(() => {
    if (!menu) return;
    catalogLink.current?.focus();
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setMenu(false);
      menuButton.current?.focus();
    };
    document.addEventListener('keydown', closeOnEscape);
    return () => document.removeEventListener('keydown', closeOnEscape);
  }, [menu, setMenu]);

  return <div className="integration-shell">
    {menu && <button className="integration-scrim" type="button" aria-label="Закрыть меню" onClick={() => setMenu(false)}/>}
    <aside className={`integration-sidebar ${menu ? 'is-open' : ''}`} id="workspace-navigation">
      <a className="integration-brand" href={experimentsUrl} target="_blank" rel="noreferrer">
        <span className="integration-mark"><FlaskConical size={22} strokeWidth={1.9}/></span>
        <strong>Пространство<br/>экспериментов</strong>
      </a>
      <nav className="integration-navigation" aria-label="Разделы">
        <a ref={catalogLink} className="integration-nav-item integration-catalog" href={experimentsUrl} target="_blank" rel="noreferrer"><LayoutGrid size={18}/> Каталог экспериментов <ArrowUpRight size={14}/></a>
        <p className="integration-nav-label">Подготовка к уроку</p>
        <button className="integration-nav-item" type="button" aria-current={page === 'studio' ? 'page' : undefined} onClick={() => onNavigate('studio')}><FileStack size={18}/> Раздаточные материалы</button>
        <button className="integration-nav-item" type="button" aria-current={page === 'library' ? 'page' : undefined} onClick={() => onNavigate('library')}><FolderOpen size={18}/> Мои материалы</button>
      </nav>
      <button className="integration-nav-item integration-help" type="button" onClick={() => { setMenu(false); onHelp(); }}><CircleHelp size={18}/> Как пользоваться</button>
    </aside>
    <div className="integration-body">
      <header className="integration-topbar">
        <div className="integration-topbar-inner">
          <button ref={menuButton} className="icon-button integration-menu-button" type="button" aria-label={menu ? 'Закрыть меню' : 'Открыть меню'} aria-controls="workspace-navigation" aria-expanded={menu} onClick={() => setMenu(!menu)}>{menu ? <X size={20}/> : <Menu size={20}/>}</button>
          <nav className="integration-crumbs" aria-label="Расположение">
            <a href={experimentsUrl} target="_blank" rel="noreferrer">Эксперименты</a><ChevronRight size={15}/><strong aria-current="page">{page === 'studio' ? 'Раздаточные материалы' : 'Мои материалы'}</strong>
          </nav>
          <div className="integration-actions">
            {(mode === 'demo' || mode === 'unconfigured') && <span className="integration-mode" role="status">{mode === 'demo' ? 'Деморежим' : 'ИИ не настроен'}</span>}
            {usage && usage.limit > 0 && <QuotaMeter usage={usage}/>}
            <button className="icon-button integration-top-help" type="button" title="Как пользоваться" aria-label="Справка" onClick={onHelp}><CircleHelp size={19}/></button>
          </div>
        </div>
      </header>
      <main className="integration-main">{children}</main>
    </div>
  </div>;
}

function QuotaMeter({ usage }: { usage: Usage }) {
  const remaining = Math.min(usage.limit, Math.max(0, usage.remaining));
  return <div className="integration-quota" title={`Осталось ${remaining} из ${usage.limit} запросов`}>
    <div className="integration-quota-caption"><span className="integration-quota-long">Дневной лимит ИИ</span><span className="integration-quota-short">Лимит ИИ</span><strong>{remaining} / {usage.limit}</strong></div>
    <progress aria-label="Осталось запросов ИИ" aria-valuetext={`${remaining} из ${usage.limit}`} max={usage.limit} value={remaining}/>
  </div>;
}

export function ToolIntro({ compact = false }: { compact?: boolean }) {
  return <section className={`tool-intro${compact ? ' tool-intro-compact' : ''}`} aria-labelledby="page-title">
    <span className="tool-icon" aria-hidden="true"><FileStack size={28} strokeWidth={1.65}/></span>
    <div className="tool-intro-copy">
      <h1 id="page-title">Генератор раздаточных материалов</h1>
      {!compact && <p>Теория, практика и проверочные работы по программе ФГОС.</p>}
    </div>
    {!compact && <span className="tool-subject"><BookOpen size={16}/> Русский язык <span>·</span> 5–9 классы</span>}
  </section>;
}

export function StepBar({ current, reachable, onStep }: { current: number; reachable: number; onStep: (step: number) => void }) {
  return <nav className="stepbar" aria-label="Этапы работы">{steps.map((step, index) => <button key={step.title} type="button" className={`step ${index === current ? 'active' : ''} ${index < current ? 'done' : ''}`} aria-current={index === current ? 'step' : undefined} disabled={index > reachable} onClick={() => onStep(index)}>
    <span className="step-number">{index < current ? <Check size={17}/> : index + 1}</span><span className="step-text"><strong>{step.title}</strong><small>{step.detail}</small></span>{index < steps.length - 1 && <ChevronRight className="step-arrow" size={17}/>}
  </button>)}</nav>;
}

export function StudioGuide({ programTitle }: { programTitle?: string }) {
  const materials = [
    { icon: BookOpen, title: 'Теория', detail: 'Правила, примеры и таблицы' },
    { icon: PencilLine, title: 'Практика', detail: 'Упражнения с подсказками' },
    { icon: ListChecks, title: 'Самостоятельная', detail: 'Быстрая проверка темы' },
    { icon: ClipboardCheck, title: 'Контрольная', detail: 'Варианты и отдельный ключ' },
  ];
  return <aside className="studio-aside">
    {programTitle ? <section className="panel guide-panel">
      <div className="panel-heading compact"><span className="heading-icon"><BookOpen size={17}/></span><h2>Выбранная программа</h2></div>
      <p className="guide-program">{programTitle}</p>
    </section> : <section className="panel guide-panel">
      <div className="panel-heading compact"><h2>Что можно подготовить</h2></div>
      <ul className="guide-steps">{materials.map(({ icon: Icon, title, detail }) => <li key={title}><span className="guide-icon"><Icon size={15}/></span><div><strong>{title}</strong><small>{detail}</small></div></li>)}</ul>
    </section>}
    <section className="formats-panel">
      <span className="heading-icon format-icon"><ArrowDownToLine size={20}/></span>
      <div>
        <h2>Форматы экспорта</h2>
        <p>Word для правок, PDF для печати, PPTX для показа теории и практики.</p>
        <div className="format-pills"><span>DOCX</span><span>PDF</span><span>PPTX</span></div>
      </div>
    </section>
  </aside>;
}

export function HelpDialog({ onClose }: { onClose: () => void }) {
  return <Dialog title="Как пользоваться генератором" onClose={onClose}><div className="dialog-body help-body">
    <ol><li><strong>Добавьте рабочую программу.</strong> Подойдёт файл PDF, DOCX, PPTX или TXT. Для фрагмента можно указать класс вручную.</li>
      <li><strong>Выберите параметры.</strong> Укажите класс, темы, подтемы и типы материалов. Для контрольной и самостоятельной настройте задания в отдельных блоках.</li>
      <li><strong>Проверьте материал.</strong> В редакторе можно изменить текст и ответы, отправить запрос на правку или восстановить сохранённую версию.</li>
      <li><strong>Скачайте результат.</strong> Лист для учеников и ключ для преподавателя скачиваются раздельно в Word или PDF. Теорию и практику можно скачать в PPTX. В режиме показа практики используйте кнопки для открытия подсказки и ответа.</li></ol>
    <div className="dialog-actions"><button className="button primary" onClick={onClose}>Понятно</button></div>
  </div></Dialog>;
}
