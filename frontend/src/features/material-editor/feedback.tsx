import { Check, MessageSquare, PencilLine, ThumbsUp } from 'lucide-react';
import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import type { MaterialFeedback, MaterialRating } from '../../entities/material';
import { api } from '../../entities/material/api';
import { ErrorNotice, message, Spinner } from '../../shared/ui';
import './feedback.css';

const options = [
  { value: 5, label: 'Подходит', Icon: ThumbsUp },
  { value: 1, label: 'Нужны правки', Icon: PencilLine },
] as const;

type FeedbackChoice = typeof options[number]['value'];

function choiceForRating(rating: MaterialRating): FeedbackChoice {
  return rating >= 4 ? 5 : 1;
}

export function MaterialFeedbackPanel({ materialId, revision, dirty }: { materialId: string; revision: number; dirty: boolean }) {
  const heading = useId();
  const ratingGroup = useId();
  const request = useRef<AbortController | null>(null);
  const [feedback, setFeedback] = useState<MaterialFeedback | null>();
  const [rating, setRating] = useState<FeedbackChoice>();
  const [comment, setComment] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const saved = Boolean(feedback && choiceForRating(feedback.rating) === rating && (rating === 5 || feedback.comment === comment.trim()));

  useEffect(() => {
    const controller = new AbortController();
    request.current = controller;
    void api.feedback(materialId, controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      if (result && result.revision !== revision) {
        setError('Версия материала обновилась. Перезагрузите страницу, чтобы оценить её.');
        return;
      }
      const current = result ? choiceForRating(result.rating) : undefined;
      setFeedback(result);
      setRating(current);
      setComment(current === 1 ? result?.comment ?? '' : '');
    }).catch((failure) => {
      if (!controller.signal.aborted) setError(message(failure));
    });
    return () => controller.abort();
  }, [materialId, revision, loadAttempt]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const controller = request.current;
    if (!controller || !rating || feedback === undefined || saving || saved) return;
    setSaving(true);
    setError('');
    try {
      const result = await api.saveFeedback(materialId, { revision, rating, comment: rating === 1 ? comment.trim() : '' }, controller.signal);
      if (!controller.signal.aborted) {
        setFeedback(result);
        setComment(result.comment);
      }
    } catch (failure) {
      if (!controller.signal.aborted) setError(message(failure));
    } finally {
      if (!controller.signal.aborted) setSaving(false);
    }
  }

  return <section className="export-group material-feedback" aria-labelledby={heading}>
    <div className="export-group-title">
      <span className="mini-icon"><MessageSquare size={17} aria-hidden="true"/></span>
      <div><h3 id={heading}>Оценить материал</h3>{dirty && <small>Отзыв относится к сохранённому результату.</small>}</div>
    </div>
    {feedback === undefined ? <>
      <ErrorNotice error={error}/>
      {error ? <button className="text-button" type="button" onClick={() => { setError(''); setLoadAttempt((attempt) => attempt + 1); }}>Загрузить отзыв снова</button>
        : <p className="feedback-status" role="status"><Spinner/> Загружаем отзыв…</p>}
    </> : <form className="feedback-form" onSubmit={(event) => void submit(event)}>
      <fieldset className="feedback-score" disabled={saving}>
        <legend>Подходит для урока?</legend>
        <div className="feedback-options">
          {options.map(({ value, label, Icon }) => <label className="feedback-option" key={value}>
            <input type="radio" name={ratingGroup} value={value} checked={rating === value} onChange={() => { setRating(value); setError(''); }}/>
            <Icon size={15} aria-hidden="true"/>
            <span>{label}</span>
          </label>)}
        </div>
      </fieldset>
      {rating === 1 && <label className="feedback-comment">Что не так с материалом? <small>(необязательно)</small>
        <textarea value={comment} maxLength={2000} rows={3} disabled={saving} onChange={(event) => { setComment(event.target.value); setError(''); }}
          placeholder="Например, неверные ответы или задания не по теме"/>
      </label>}
      <ErrorNotice error={error}/>
      {saved ? <p className="feedback-status feedback-saved" role="status"><Check size={16} aria-hidden="true"/> Отзыв сохранён</p>
        : <button className="button secondary feedback-submit" type="submit" disabled={rating === undefined || saving}>
          {saving && <Spinner/>} {feedback ? 'Обновить отзыв' : 'Отправить отзыв'}
        </button>}
    </form>}
  </section>;
}
