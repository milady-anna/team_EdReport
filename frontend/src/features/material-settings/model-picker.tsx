import { type Kind, type ModelCatalog, type ModelSelections, modelDisplayName, selectedModelId } from '../../entities/material';
import { ErrorNotice, Spinner } from '../../shared/ui';

export type ModelCatalogState = { status: 'loading' } | { status: 'error'; error: string } | { status: 'ready'; catalog: ModelCatalog };

const kindLabels: Record<Kind, string> = {
  theory: 'Модель для теории',
  practice: 'Модель для практики',
  independent: 'Модель для самостоятельной',
  test: 'Модель для контрольной',
};

export function ModelPicker({ state, selectedKinds, selections, onChange, onRetry }: {
  state: ModelCatalogState; selectedKinds: Kind[]; selections: ModelSelections;
  onChange: (kind: Kind, id: string) => void; onRetry: () => void;
}) {
  const catalog = state.status === 'ready' ? state.catalog : null;
  const models = catalog?.models ?? [];
  const providerIssues = Object.entries(catalog?.provider_issues ?? {});

  return <fieldset className="field-section">
    <legend>Модели ИИ</legend>
    {state.status === 'loading' && <p className="field-hint subtopic-loading" role="status"><Spinner/> Загружаем список моделей…</p>}
    {state.status === 'error' && <ErrorNotice error={state.error}/>}
    {state.status === 'ready' && !models.length && <p className="field-hint" role="status">На сервере нет подключённых моделей.</p>}
    {providerIssues.map(([provider, issue]) => <p className="field-hint" role="status" key={provider}>{issue}</p>)}
    {(state.status === 'error' || (state.status === 'ready' && (!models.length || providerIssues.length > 0))) &&
      <button type="button" className="text-button" onClick={onRetry}>Обновить список моделей</button>}
    {!!models.length && <div className="field-row model-selection-grid">
      {selectedKinds.map((kind) => {
        const value = selectedModelId(kind, selections, catalog);
        const available = models.some((model) => model.id === value);
        return <label key={kind}>{kindLabels[kind]}
          <select value={value} aria-invalid={!available || undefined} onChange={(event) => onChange(kind, event.target.value)}>
            {!available && <option value={value} disabled>{value ? 'Модель недоступна' : 'Выберите модель'}</option>}
            {models.map((model) => <option key={model.id} value={model.id}>{modelDisplayName(model)}</option>)}
          </select>
        </label>;
      })}
    </div>}
  </fieldset>;
}
