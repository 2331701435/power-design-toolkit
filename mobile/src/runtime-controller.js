/** Own one offline Worker session; stopped sessions cannot affect a replacement. */
export function createRuntimeController({ createWorker, onProgress = () => {}, onFailure = () => {} }) {
  let current = null;
  let sequence = 0;
  const pending = new Map();
  const asError = (value) => value instanceof Error ? value : new Error(String(value));

  function stop(reason = '离线核心已停止。') {
    const session = current;
    current = null;
    if (session?.worker) {
      session.worker.onmessage = null;
      session.worker.onerror = null;
      session.worker.onmessageerror = null;
      session.worker.terminate();
    }
    const error = asError(reason);
    for (const request of pending.values()) request.reject(error);
    pending.clear();
  }

  function fail(session, reason) {
    if (current !== session) return;
    const error = asError(reason);
    stop(error);
    onFailure(error);
  }

  function request(session, action, payload = {}) {
    if (!session?.worker || current !== session) return Promise.reject(new Error('离线核心尚未启动。'));
    const id = ++sequence;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      try { session.worker.postMessage({ id, action, payload }); }
      catch (error) { pending.delete(id); reject(error); }
    });
  }

  async function start() {
    stop('离线核心正在重新启动。');
    const session = { worker: null };
    current = session;
    try {
      const worker = createWorker();
      session.worker = worker;
      worker.onmessage = ({ data }) => {
        if (current !== session) return;
        if (!data || typeof data !== 'object') { fail(session, '离线核心返回了无法读取的消息。'); return; }
        if (data.type === 'progress') { onProgress(data.message); return; }
        const waiting = pending.get(data.id);
        if (!waiting) return;
        pending.delete(data.id);
        if (data.ok) waiting.resolve(data);
        else {
          const error = new Error(data.error?.message || '计算未完成，请检查输入。');
          error.detail = data;
          waiting.reject(error);
        }
      };
      worker.onerror = (event) => {
        if (current !== session) return;
        event.preventDefault?.();
        fail(session, event.message || '当前系统的 WebView 未能加载离线运行环境。');
      };
      worker.onmessageerror = () => fail(session, '无法读取离线核心的回复，请重新加载。');
      await request(session, 'init');
      const response = await request(session, 'catalog');
      if (current !== session) throw new Error('离线核心已经重新启动。');
      return response.result;
    } catch (error) {
      fail(session, error);
      throw error;
    }
  }

  return { start, stop, call: (action, payload) => request(current, action, payload) };
}
