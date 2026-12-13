import { AlertCircle, LoaderCircle, X } from 'lucide-react';
import { useEffect, useRef, type ReactNode } from 'react';

export function ErrorNotice({ error }: { error: string }) {
  return error ? <p className="error-notice" role="alert"><AlertCircle size={18} />{error}</p> : null;
}

export function Spinner() {
  return <LoaderCircle size={18} className="spin" aria-hidden="true" />;
}

export function Dialog({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return <dialog ref={ref} className="dialog" aria-label={title} onCancel={(event) => { event.preventDefault(); onClose(); }} onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <div className="dialog-content">
      <header className="dialog-heading"><h2>{title}</h2><button className="icon-button" type="button" aria-label="Закрыть" onClick={onClose}><X size={21}/></button></header>
      {children}
    </div>
  </dialog>;
}

export function message(error: unknown) {
  return error instanceof Error ? error.message : 'Произошла ошибка. Попробуйте ещё раз.';
}
