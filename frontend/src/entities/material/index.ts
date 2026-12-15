export const grades = [5, 6, 7, 8, 9] as const;
export type Grade = typeof grades[number];
export const kinds = {
  theory: { label: 'Теория', description: 'Правила и примеры' },
  practice: { label: 'Практика', description: 'Упражнения по теме' },
  independent: { label: 'Самостоятельная', description: 'Короткая проверка' },
  test: { label: 'Контрольная', description: 'Проверка по темам' },
};
export type Kind = keyof typeof kinds;
export const difficulties = { easy: 'Простая', medium: 'Средняя', hard: 'Сложная', mixed: 'Смешанная' };
export const taskTypes = { choice: 'Выбор ответа', fill: 'Пропуск', boolean: 'Верно / неверно', short: 'Краткий ответ', extended: 'Развёрнутый ответ' };
export type TaskType = keyof typeof taskTypes;
export type Mode = 'demo' | 'gigachat' | 'yandex' | 'unconfigured';
export type ModelProvider = 'gigachat' | 'yandex';
export type GenerationModel = { id: string; label: string; provider: ModelProvider };
export type ModelCatalog = {
  models: GenerationModel[];
  default_model_id: string | null;
  provider_issues?: Record<string, string>;
};
export type ModelSelections = Partial<Record<Kind, string>>;
export type Audience = 'students' | 'answers';
export type FileFormat = 'docx' | 'pdf' | 'pptx';
export type SourceReference = { title: string; url: string; kind?: 'reference' | 'textbook'; basis?: 'contents' | 'excerpt' | 'checked' };
export type Subtopic = {
  id: string;
  title: string;
  description: string;
  textbook?: { key: string; locator: string; source: SourceReference } | null;
};
export type SubtopicSuggestions = { subtopics: Subtopic[]; sources: SourceReference[]; origin?: 'textbook' | ModelProvider };
export type Topic = { id: string; title: string; grade: Grade; context: string; page?: number | null; subtopics?: Subtopic[] };
export type Program = { id: string; title: string; filename: string; topics: Topic[] };
export type Settings = {
  subject: 'russian'; grade: Grade; topic_ids: string[]; kind: Kind;
  difficulty: keyof typeof difficulties; assignment_count: number; variant_count: number;
  task_count: number; task_types: TaskType[]; notes: string; subtopic_ids?: Record<string, string[]>;
  model_id?: string | null;
};
export type SettingsGroup = 'lesson' | 'independent' | 'test';
export type SettingsDrafts = Record<SettingsGroup, Settings>;
export type Task = { type: TaskType; prompt: string; example?: string; hint?: string; options: string[]; answer: string; explanation: string };
export type Variant = { title: string; tasks: Task[] };
export type Work = { title: string; variants: Variant[] };
export type TheoryExample = { text: string; explanation: string };
export type TheoryRule = { text: string; example: string; explanation: string };
export type TheoryTable = { title: string; headers: string[]; rows: string[][] };
export type TheoryChapter = { title: string; body: string };
export type TheorySection = {
  title: string; body: string; chapters?: TheoryChapter[]; rules?: (TheoryRule | string)[]; examples?: TheoryExample[]; exceptions?: string[]; tables?: TheoryTable[];
};
export type QualityReview = { checked_sections: number; checked_tasks: number; corrected: number; issues: string[]; partial: boolean };
export type MaterialRating = 1 | 2 | 3 | 4 | 5;
export type FeedbackDraft = { revision: number; rating: MaterialRating; comment: string };
export type MaterialFeedback = FeedbackDraft & { updated_at: string };
export type Material = {
  title: string; theory: TheorySection[]; practice: Task[]; works: Work[]; sources?: SourceReference[]; quality_review?: QualityReview | null;
};
export type Project = {
  id: string; program_id: string; settings: Settings; topics: Topic[]; material: Material;
  mode: Mode; revision: number; created_at: string; updated_at: string; batch_id?: string | null;
  model?: GenerationModel | null;
};
export type RelatedMaterial = { id: string; kind: Kind; title: string };
export type Version = { revision: number; updated_at: string; material: Material };
export type Usage = { used: number; limit: number; remaining: number };
export type Statistics = { programs: number; materials: number; versions: number; exports: number };
export const isAssessment = (kind: Kind) => kind === 'test' || kind === 'independent';
export const formatDate = (date: string) => new Intl.DateTimeFormat('ru', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(date));
export const settingsGroup = (kind: Kind): SettingsGroup => kind === 'independent' || kind === 'test' ? kind : 'lesson';

export function modelDisplayName(model: GenerationModel): string {
  return model.id === 'gigachat' && model.label === 'GigaChat-2' ? 'GigaChat 2 Lite' : model.label;
}

const yandexModelAliases = new Map([
  ['yandex:yandexgpt/latest', 'yandex:yandexgpt-5-pro'],
  ['yandex:yandexgpt/rc', 'yandex:yandexgpt-5.1'],
]);

function canonicalModelId(id: string, models: GenerationModel[]): string {
  const canonical = yandexModelAliases.get(id);
  if (!canonical) return id;
  return models.find((model) => model.id === canonical || model.id === `${canonical}/latest`)?.id ?? id;
}

export function modelCatalogForPicker(catalog: ModelCatalog): ModelCatalog {
  const models = catalog.models.filter((model) =>
    model.id !== 'yandex:yandexgpt/deprecated' && canonicalModelId(model.id, catalog.models) === model.id);
  const defaultId = catalog.default_model_id;
  if (!defaultId) return { ...catalog, models };
  const canonicalDefault = canonicalModelId(defaultId, models);
  return {
    ...catalog, models,
    default_model_id: models.some((model) => model.id === canonicalDefault) ? canonicalDefault : models[0]?.id ?? null,
  };
}

export function selectedModelId(kind: Kind, selections: ModelSelections, catalog: ModelCatalog | null): string {
  const id = selections[kind] ?? catalog?.default_model_id ?? '';
  return catalog ? canonicalModelId(id, catalog.models) : id;
}

export const generationFocusCount = ({ topic_ids, subtopic_ids }: Pick<Settings, 'topic_ids' | 'subtopic_ids'>) =>
  topic_ids.reduce((total, topicId) => total + Math.max(1, subtopic_ids?.[topicId]?.length ?? 0), 0);
export function asTheoryRule(rule: TheoryRule | string): TheoryRule {
  return typeof rule === 'string' ? { text: rule, example: '', explanation: '' } : rule;
}

export function makeDrafts(program: Program, grade = program.topics[0]?.grade ?? 5): SettingsDrafts {
  const create = (kind: Kind): Settings => ({
    subject: 'russian', grade, topic_ids: [], kind, difficulty: 'medium',
    assignment_count: 1, variant_count: 1, task_count: 5, task_types: ['choice', 'short'], notes: '',
  });
  return { lesson: create('practice'), independent: create('independent'), test: create('test') };
}
