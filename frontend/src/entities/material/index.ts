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
export type Mode = 'demo' | 'gigachat' | 'unconfigured';
export type Audience = 'students' | 'answers';
export type FileFormat = 'docx' | 'pdf' | 'pptx';
export type Topic = { id: string; title: string; grade: Grade; context: string; page?: number | null };
export type Program = { id: string; title: string; filename: string; topics: Topic[] };
export type Settings = {
  subject: 'russian'; grade: Grade; topic_ids: string[]; kind: Kind;
  difficulty: keyof typeof difficulties; assignment_count: number; variant_count: number;
  task_count: number; task_types: TaskType[]; notes: string;
};
export type SettingsGroup = 'lesson' | 'independent' | 'test';
export type SettingsDrafts = Record<SettingsGroup, Settings>;
export type Task = { type: TaskType; prompt: string; example?: string; hint?: string; options: string[]; answer: string; explanation: string };
export type Variant = { title: string; tasks: Task[] };
export type Work = { title: string; variants: Variant[] };
export type TheoryExample = { text: string; explanation: string };
export type TheoryTable = { title: string; headers: string[]; rows: string[][] };
export type TheoryChapter = { title: string; body: string };
export type TheorySection = {
  title: string; body: string; chapters?: TheoryChapter[]; rules?: string[]; examples?: TheoryExample[]; exceptions?: string[]; tables?: TheoryTable[];
};
export type Material = { title: string; theory: TheorySection[]; practice: Task[]; works: Work[] };
export type Project = {
  id: string; program_id: string; settings: Settings; topics: Topic[]; material: Material;
  mode: Mode; revision: number; created_at: string; updated_at: string; batch_id?: string | null;
};
export type RelatedMaterial = { id: string; kind: Kind; title: string };
export type Version = { revision: number; updated_at: string; material: Material };
export type Usage = { used: number; limit: number; remaining: number };
export type Statistics = { programs: number; materials: number; versions: number; exports: number };
export const isAssessment = (kind: Kind) => kind === 'test' || kind === 'independent';
export const formatDate = (date: string) => new Intl.DateTimeFormat('ru', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(date));
export const settingsGroup = (kind: Kind): SettingsGroup => kind === 'independent' || kind === 'test' ? kind : 'lesson';
export function makeDrafts(program: Program, grade = program.topics[0]?.grade ?? 5): SettingsDrafts {
  const create = (kind: Kind): Settings => ({
    subject: 'russian', grade, topic_ids: [], kind, difficulty: 'medium',
    assignment_count: 1, variant_count: 1, task_count: 5, task_types: ['choice', 'short'], notes: '',
  });
  return { lesson: create('practice'), independent: create('independent'), test: create('test') };
}
