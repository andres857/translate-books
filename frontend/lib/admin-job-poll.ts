/* Sondeo de la página de revisión del admin: mientras el libro se procesa se pide el estado ligero (getJob)
   y el resumen completo solo cuando el estado cambia. Sin React: los temporizadores son inyectables. */

type PollJob = { status: string; recomposing: boolean };

const FINAL = ["done", "failed", "cancelled"];

export function isFinalStatus(status: string): boolean {
  return FINAL.includes(status);
}

/** ¿Hay que recargar el resumen completo? Cambia el estado, o termina una recomposición. */
export function shouldReloadSummary(prev: PollJob, next: PollJob): boolean {
  return next.status !== prev.status || (prev.recomposing && !next.recomposing);
}

export interface JobPollOptions<J extends PollJob, S extends { job: PollJob }> {
  id: string | number;
  /** El trabajo tal como lo mostró el último resumen; si ya es final no se sondea. */
  initialJob: PollJob;
  getJob: (id: string | number) => Promise<J>;
  getSummary: (id: string | number) => Promise<S>;
  onJob: (job: J) => void;
  onSummary: (summary: S) => void;
  onError: (message: string) => void;
  intervalMs?: number;
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (handle: unknown) => void;
}

/** Inicia el sondeo y devuelve la función que lo detiene (desmontaje). */
export function startJobPolling<J extends PollJob, S extends { job: PollJob }>(
  opts: JobPollOptions<J, S>,
): () => void {
  const {
    id, initialJob, getJob, getSummary, onJob, onSummary, onError, intervalMs = 2500,
    setTimer = (fn, ms) => setTimeout(fn, ms),
    clearTimer = (h) => clearTimeout(h as ReturnType<typeof setTimeout>),
  } = opts;
  let stopped = false;
  let handle: unknown = null;
  let prev: PollJob = initialJob;

  const stop = () => {
    stopped = true;
    if (handle !== null) clearTimer(handle);
    handle = null;
  };
  const schedule = () => {
    if (!stopped) handle = setTimer(tick, intervalMs);
  };
  const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

  async function tick() {
    handle = null;
    try {
      const job = await getJob(id);
      if (stopped) return;
      onJob(job);
      if (shouldReloadSummary(prev, job)) {
        const summary = await getSummary(id);
        if (stopped) return;
        onSummary(summary);
        prev = summary.job;
        if (isFinalStatus(prev.status)) return stop();
      } else {
        prev = job;
      }
    } catch (e) {
      if (stopped) return;
      onError(message(e));
    }
    schedule();
  }

  if (isFinalStatus(initialJob.status)) stopped = true;
  else schedule();
  return stop;
}
