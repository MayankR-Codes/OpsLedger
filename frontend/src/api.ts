// One HTTP boundary for the anonymous session. Browser credentials stay in
// HttpOnly cookies. Activity entries exclude prompts, IDs used for approval and keys.
import type { ChatResult, Decision, Entry, Execution, History, Lookup, Operation, Order, Pair, Policy, Preview, Refund } from './types'

const base = (import.meta.env.VITE_API_URL || '').trim().replace(/\/+$/, '')
export const docsURL = base + '/docs'
export const explain = (err: unknown) => err instanceof Error ? err.message : 'Request failed.'

function problem(status: number) {
  if (status === 429) return 'Too many requests. Wait a moment before trying again.'
  if (status === 503) return 'Service temporarily unavailable.'
  if (status === 502 || status === 504) return 'The server did not return a result.'
  return 'Request failed (HTTP ' + status + ').'
}

export function createApi(log: (entry: Entry) => void) {
  let session: Promise<void> | undefined
  async function request<T>(path: string, step: string, body?: object): Promise<T> {
    const started = performance.now()
    const method = body ? 'POST' : 'GET'
    let outcome = 'Unavailable'
    let detail: object = { method, path }
    try {
      const response = await fetch(base + path, {
        method, credentials: 'include', cache: 'no-store', signal: AbortSignal.timeout(60000),
        ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
      })
      outcome = 'HTTP ' + response.status
      if (!response.ok) throw new Error(problem(response.status))
      const result = await response.json()
      outcome = result.code || (result.abstained ? 'Abstained' : result.status || 'OK')
      if (result.code === 'SESSION_REQUIRED') session = undefined
      detail = { method, path, http: response.status, outcome, retrieval: result.retrieval_mode,
        evidence: result.evidence, records: Array.isArray(result) ? result.length : undefined }
      return result
    } catch (err) {
      if (err instanceof DOMException && err.name === 'TimeoutError') throw new Error('Request timed out.')
      if (err instanceof TypeError) throw new Error('Cannot reach the server. Check your connection.')
      if (err instanceof SyntaxError) throw new Error('Unexpected server response.')
      throw err
    } finally {
      if (step) log({ id: 'http-' + started, time: new Date().toISOString(), step, outcome,
        ms: Math.round(performance.now() - started), detail })
    }
  }
  const approval = <T,>(action: string, body: object = {}) =>
    request<T>('/api/approvals/' + action, action, body)
  return {
    history: () => request<History>('/api/history', ''),
    health: () => request<{ status: string }>('/health', ''),
    // Coalesce first use. Reuse the cookie across turns. A failed handshake can be retried.
    ready: () => session ??= approval<{ status: 'ready' }>('session').then(() => {})
      .catch(err => { session = undefined; throw err }),
    orders: () => request<Order[]>('/api/orders?limit=200', 'Orders'),
    refunds: () => request<Refund[]>('/api/refunds?limit=200', 'Refunds'),
    chat: (message: string) => request<ChatResult>('/api/chat', 'Chat', {message}),
    policy: (question: string) => request<Policy>('/api/policy/ask', 'Policy search', {question}),
    lookup: (order_id: string) => request<Lookup>('/api/tools/order_lookup', 'Order lookup', {order_id}),
    preview: (order_id: string, reason: Decision['reason']) => approval<Preview>('preview', {order_id, reason}),
    invalidate: () => approval<{status: 'invalidated' | 'rejected'; code: string}>('invalidate'),
    chaos: (enabled: boolean) => approval<{status: 'updated' | 'rejected'; enabled: boolean | null}>('chaos', {enabled}),
    confirm: ({approval_id,idempotency_key}: Pair) => approval<Execution>('confirm', {approval_id,idempotency_key}),
    status: ({approval_id,idempotency_key}: Pair) => approval<Operation>('status', {approval_id,idempotency_key}),
  }
}

// Money is already final in integer paise. Insert the decimal separator as
// formatting only. Never derive an amount from fee percentages or dates.
export function money(paise: number | null, currency: string | null) {
  if (paise == null || !currency) return 'Unavailable'
  const digits = String(paise).padStart(3, '0')
  const whole = BigInt(digits.slice(0, -2)).toLocaleString('en-IN')
  return (currency === 'INR' ? '₹' : currency + ' ') + whole + '.' + digits.slice(-2)
}
