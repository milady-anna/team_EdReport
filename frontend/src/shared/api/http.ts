export async function assertResponse(response: Response) {
  if (response.ok) return response;
  const data = await response.json().catch(() => null);
  const detail = data?.detail;
  if (typeof detail === 'string') throw new Error(detail);
  if (Array.isArray(detail)) throw new Error('Проверьте параметры. Некоторые поля заполнены некорректно.');
  throw new Error('Сервис временно недоступен. Попробуйте ещё раз.');
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  try {
    const response = await assertResponse(await fetch(`/api${path}`, init));
    return await response.json() as T;
  } catch (error) {
    if (error instanceof TypeError) throw new Error('Не удалось связаться с сервером. Проверьте соединение и повторите попытку.');
    throw error;
  }
}

export function json(method: string, body: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
}
