// Every call to the Python API goes through here. In the local demo the person picked in "Viewing as"
// is sent with each request. With Microsoft sign-in on, Azure adds the signed-in user to each request
// and the API ignores "Viewing as", so nothing is sent (setActingAs('')).

let actingAs = '';
export const setActingAs = (pid: string) => { actingAs = pid; };

/** An error the engine raised, with a message meant for people. */
export class ApiError extends Error {}

async function call<T>(method: 'GET' | 'POST', path: string, body?: unknown): Promise<T> {
  const res = await fetch('/api' + path, {
    method,
    headers: actingAs ? { 'Content-Type': 'application/json', 'X-Aura-Person': actingAs } : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({ error: 'The server sent an unreadable answer.' }));
  // Not signed in (or the sign-in expired): go to the Microsoft sign-in page and come back here after.
  if (res.status === 401 && data.signIn) {
    window.location.href = data.signIn + '?post_login_redirect_uri=' + encodeURIComponent(window.location.pathname + window.location.hash);
    throw new ApiError('Signing you in...');
  }
  if (!res.ok) throw new ApiError(data.error || 'Request failed (' + res.status + ').');
  return data as T;
}

export const get = <T,>(path: string) => call<T>('GET', path);
export const post = <T,>(path: string, body: unknown = {}) => call<T>('POST', path, body);

/** Save text as a file in the browser: a Blob holds the text, a temporary link points at it, and clicking the link saves it. */
export function saveText(filename: string, text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}

/** Ask the API for a CSV export ({filename, csv}) and save it as a file in the browser. */
export async function downloadCsv(path: string): Promise<void> {
  const { filename, csv } = await get<{ filename: string; csv: string }>(path);
  saveText(filename, csv, 'text/csv');
}

/** The text of a file the person picked. */
export const readText = (file: File): Promise<string> => file.text();
