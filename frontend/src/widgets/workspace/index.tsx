import { ArrowDownToLine, BookOpen, Check, ChevronRight, CircleHelp, FileText, FolderOpen, Layers3, Menu, Plus, SlidersHorizontal, Sparkles, X } from 'lucide-react';
import type { ReactNode } from 'react';
import type { Mode, Usage } from '../../entities/material';
import { Dialog } from '../../shared/ui';

export const steps = [
  { title: 'Программа', detail: 'Рабочая программа ФГОС', icon: FolderOpen },
  { title: 'Настройка', detail: 'Темы и параметры', icon: SlidersHorizontal },
  { title: 'Материал', detail: 'Редактор и экспорт', icon: FileText },
];

export function Workspace({ page, onNavigate, onHelp, usage, mode, children, menu, setMenu }: {
  page: 'studio' | 'library'; onNavigate: (path: string) => void; onHelp: () => void; usage: Usage | null;
  mode: Mode | null; children: ReactNode; menu: boolean; setMenu: (value: boolean) => void;
}) {
  return <div className="workspace">
    {menu && <button className="menu-backdrop" aria-label="Закрыть меню" onClick={() => setMenu(false)} />}
    <aside className={`sidebar ${menu ? 'open' : ''}`}>
      <button className="brand" onClick={() => onNavigate('studio')}><span className="brand-icon"><Layers3 size={22} strokeWidth={2.2}/></span><span><strong>Раздатка</strong><small>Студия преподавателя</small></span></button>
      <nav className="sidebar-nav" aria-label="Разделы">
        <p>Рабочее пространство</p>
        <button className={page === 'studio' ? 'nav-item active' : 'nav-item'} aria-current={page === 'studio' ? 'page' : undefined} onClick={() => onNavigate('studio')}><Plus size={19}/> Новый материал</button>
        <button className={page === 'library' ? 'nav-item active' : 'nav-item'} aria-current={page === 'library' ? 'page' : undefined} onClick={() => onNavigate('library')}><FolderOpen size={19}/> Мои материалы</button>
      </nav>
      <div className="sidebar-bottom">
        <button className="nav-item" onClick={onHelp}><CircleHelp size={19}/> Как пользоваться</button>
        <div className="sidebar-line"/>
        <div className="sidebar-subject"><span className="mini-icon success"><BookOpen size={18}/></span><span><strong>Русский язык</strong><small>5–9 классы</small></span></div>
      </div>
    </aside>
    <div className="workspace-body">
      <header className="topbar">
        <div className="topbar-inner">
          <button className="icon-button menu-button" aria-label={menu ? 'Закрыть меню' : 'Открыть меню'} aria-expanded={menu} onClick={() => setMenu(!menu)}>{menu ? <X size={21}/> : <Menu size={21}/>}</button>
          <div className="breadcrumbs"><span>Рабочее пространство</span><ChevronRight size={14}/><strong>{page === 'studio' ? 'Конструктор' : 'Мои материалы'}</strong></div>
          <div className="topbar-right">
            {mode && <span className={`mode-chip ${mode === 'gigachat' ? 'connected' : ''}`}><span/>{mode === 'gigachat' ? 'Режим GigaChat' : mode === 'demo' ? 'Деморежим' : 'ИИ не настроен'}</span>}
            {usage && <div className="quota" title={`Использовано ${usage.used} из ${usage.limit} запросов`}><Sparkles size={16}/><span>Лимит ИИ <strong>{usage.remaining} / {usage.limit}</strong></span></div>}
            <button className="icon-button top-help" type="button" title="Как пользоваться" aria-label="Справка" onClick={onHelp}><CircleHelp size={20}/></button>
          </div>
        </div>
      </header>
      <main className="workspace-main">{children}</main>
    </div>
  </div>;
}

export function Hero({ compact = false }: { compact?: boolean }) {
  return <section className={compact ? 'hero hero-compact' : 'hero'} aria-labelledby="page-title">
    <div className="hero-content"><span className="hero-label"><Sparkles size={14} /> Подготовка к уроку</span><h1 id="page-title">Генератор раздаточного<br className="hero-break"/> материала</h1><p>От программы ФГОС до готовых заданий и отдельного листа ответов.</p></div>
    <div className="hero-art" aria-hidden="true"><div className="art-ring ring-one"/><div className="art-ring ring-two"/><span className="art-spark first">✦</span><span className="art-spark second">✧</span><span className="art-spark third">✦</span><div className="art-page rear"/><div className="art-page front"><div className="art-paper-head"><span><FileText size={17}/></span><i/></div><div className="art-line a"/><div className="art-line b"/><div className="art-answer"><b/> <i/></div><div className="art-answer"><b/> <i/></div><div className="art-answer"><b/> <i/></div></div><div className="art-check"><Check size={19} strokeWidth={3}/></div></div>
  </section>;
}

export function StepBar({ current, reachable, onStep }: { current: number; reachable: number; onStep: (step: number) => void }) {
  return <nav className="stepbar" aria-label="Этапы работы">{steps.map((step, index) => <button key={step.title} type="button" className={`step ${index === current ? 'active' : ''} ${index < current ? 'done' : ''}`} aria-current={index === current ? 'step' : undefined} disabled={index > reachable} onClick={() => onStep(index)}>
    <span className="step-number">{index < current ? <Check size={17}/> : index + 1}</span><span className="step-text"><strong>{step.title}</strong><small>{step.detail}</small></span>{index < steps.length - 1 && <ChevronRight className="step-arrow" size={17}/>}
  </button>)}</nav>;
}

export function StudioGuide({ onHelp }: { onHelp: () => void }) {
  const instructions = [
    ['Возьмите темы из программы', 'Загрузите свой файл или откройте пример.'],
    ['Настройте материал', 'Выберите класс, темы и формат заданий.'],
    ['Проверьте и скачайте', 'Внесите правки и скачайте ответы отдельно.'],
  ];
  return <aside className="studio-aside">
    <section className="panel guide-panel"><div className="panel-heading compact"><span className="heading-icon green-icon"><Sparkles size={19}/></span><h2>Как это работает</h2></div>
      <ol className="guide-steps">{instructions.map(([title, detail], index) => <li key={title}><span className="guide-number">{index + 1}</span><div><strong>{title}</strong><small>{detail}</small></div></li>)}</ol>
      <button className="text-button guide-link" onClick={onHelp}>Открыть инструкцию <ChevronRight size={16}/></button>
    </section>
    <section className="formats-panel"><span className="heading-icon format-icon"><ArrowDownToLine size={20}/></span><div><h2>Экспорт в двух форматах</h2><p>Word для правок и PDF для печати.</p><div className="format-pills"><span>DOCX</span><span>PDF</span></div></div></section>
  </aside>;
}

export function HelpDialog({ onClose }: { onClose: () => void }) {
  return <Dialog title="Как пользоваться Раздаткой" onClose={onClose}><div className="dialog-body help-body">
    <ol><li><strong>Добавьте рабочую программу.</strong> Подойдёт файл PDF, DOCX, PPTX или TXT. Для фрагмента можно указать класс вручную.</li>
      <li><strong>Выберите параметры.</strong> Укажите класс и типы материалов. Для контрольной и самостоятельной задайте темы, сложность, варианты и задания в отдельных блоках.</li>
      <li><strong>Проверьте материал.</strong> В редакторе можно изменить текст и ответы, отправить запрос на правку или восстановить сохранённую версию.</li>
      <li><strong>Скачайте результат.</strong> Лист для учеников и ключ для преподавателя скачиваются раздельно в Word или PDF.</li></ol>
    <div className="dialog-actions"><button className="button primary" onClick={onClose}>Понятно</button></div>
  </div></Dialog>;
}
