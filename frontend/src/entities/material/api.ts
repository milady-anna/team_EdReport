import { assertResponse, json, request } from '../../shared/api/http';
import { modelCatalogForPicker } from './index';
import type { Audience, FeedbackDraft, FileFormat, Grade, Material, MaterialFeedback, Mode, ModelCatalog, Program, Project, RelatedMaterial, Settings, Statistics, SubtopicSuggestions, Usage, Version } from './index';

async function downloadAttachment(path: string, defaultName: string) {
  const response = await assertResponse(await fetch(path));
  const disposition = response.headers.get('Content-Disposition') ?? '';
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  const name = encoded ? decodeURIComponent(encoded) : defaultName;
  const url = URL.createObjectURL(await response.blob());
  const anchor = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const api = {
  health: () => request<{ mode: Mode }>('/health'),
  models: (signal?: AbortSignal) => request<ModelCatalog>('/models', { signal }).then(modelCatalogForPicker),
  usage: () => request<Usage>('/usage'),
  statistics: () => request<Statistics>('/statistics'),
  programs: () => request<Program[]>('/programs'),
  sample: () => request<Program>('/programs/sample', { method: 'POST' }),
  subtopics: (programId: string, topicId: string) => request<SubtopicSuggestions>(`/programs/${encodeURIComponent(programId)}/topics/${encodeURIComponent(topicId)}/subtopics`, { method: 'POST' }),
  upload(file: File, grade?: Grade) {
    const form = new FormData();
    form.append('file', file);
    if (grade) form.append('grade', String(grade));
    return request<Program>('/programs', { method: 'POST', body: form });
  },
  list: () => request<Project[]>('/materials'),
  get: (id: string) => request<Project>(`/materials/${id}`),
  related: (id: string) => request<RelatedMaterial[]>(`/materials/${id}/related`),
  generate: (program_id: string, settings: Settings) => request<Project>('/materials', json('POST', { program_id, settings })),
  generateBatch: (program_id: string, materials: Settings[]) => request<Project[]>('/materials/batch', json('POST', { program_id, materials })),
  save: (id: string, material: Material, revision: number) => request<Project>(`/materials/${id}`, json('PUT', { material, revision })),
  revise: (id: string, instruction: string, revision: number) => request<Project>(`/materials/${id}/revise`, json('POST', { instruction, revision })),
  versions: (id: string) => request<Version[]>(`/materials/${id}/versions`),
  restore: (id: string, source_revision: number, revision: number) => request<Project>(`/materials/${id}/restore`, json('POST', { source_revision, revision })),
  feedback: (id: string, signal?: AbortSignal) => request<MaterialFeedback | null>(`/materials/${id}/feedback`, { signal }),
  saveFeedback: (id: string, draft: FeedbackDraft, signal?: AbortSignal) => request<MaterialFeedback>(`/materials/${id}/feedback`, { ...json('PUT', draft), signal }),
  download(id: string, audience: Audience, format: FileFormat) {
    const defaultName = format === 'pptx' ? 'Презентация' : audience === 'answers' ? 'Ответы' : 'Раздатка';
    return downloadAttachment(`/api/materials/${id}/export/${audience}/${format}`, `${defaultName}.${format}`);
  },
};
