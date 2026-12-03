import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { shouldReloadSummary, startJobPolling } from "@/lib/admin-job-poll";

type J = { status: string; recomposing: boolean; progress: number; stage: string };
const job = (status: string, extra: Partial<J> = {}): J => ({ status, recomposing: false, progress: 0, stage: "a", ...extra });

function setup(initial: J, seq: (n: number) => J, summaryJob?: (n: number) => J) {
  let n = 0;
  let s = 0;
  const getJob = vi.fn(async () => seq(++n));
  const getSummary = vi.fn(async () => ({ job: summaryJob ? summaryJob(++s) : seq(n) }));
  const onJob = vi.fn();
  const onSummary = vi.fn();
  const onError = vi.fn();
  const stop = startJobPolling({ id: 7, initialJob: initial, getJob, getSummary, onJob, onSummary, onError });
  return { getJob, getSummary, onJob, onSummary, onError, stop };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("sondeo del admin", () => {
  it("CA-1: running sondea el estado ligero cada 2,5 s y no pide el resumen", async () => {
    const p = setup(job("running"), (n) => job("running", { progress: n * 10, stage: `etapa${n}` }));
    await vi.advanceTimersByTimeAsync(10_000);
    expect(p.getJob).toHaveBeenCalledTimes(4);
    expect(p.getSummary).toHaveBeenCalledTimes(0);
    expect(p.onJob).toHaveBeenLastCalledWith(job("running", { progress: 40, stage: "etapa4" }));
    p.stop();
  });

  it("CA-2: al pasar a done recarga el resumen una vez y se detiene", async () => {
    const p = setup(job("running"), (n) => job(n < 2 ? "running" : "done"));
    await vi.advanceTimersByTimeAsync(30_000);
    expect(p.getJob).toHaveBeenCalledTimes(2);
    expect(p.getSummary).toHaveBeenCalledTimes(1);
    expect(p.onSummary).toHaveBeenCalledTimes(1);
  });

  it("CA-3: un trabajo final desde el principio no sondea", async () => {
    for (const st of ["done", "failed", "cancelled"]) {
      const p = setup(job(st), () => job(st));
      await vi.advanceTimersByTimeAsync(10_000);
      expect(p.getJob).not.toHaveBeenCalled();
      expect(p.getSummary).not.toHaveBeenCalled();
      expect(vi.getTimerCount()).toBe(0);
    }
  });

  it("CA-4: recomposing true -> false recarga el resumen y sigue sondeando mientras no sea final", async () => {
    const p = setup(
      job("running", { recomposing: true }),
      (n) => job("running", { recomposing: n < 2 }),
      () => job("running"),
    );
    await vi.advanceTimersByTimeAsync(5_000);
    expect(p.getSummary).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(p.getJob).toHaveBeenCalledTimes(4);
    expect(p.getSummary).toHaveBeenCalledTimes(1);
    p.stop();
  });

  it("CA-4: durante una recomposición queued -> running -> done recarga en cada cambio y termina", async () => {
    const states = ["queued", "running", "running", "done"];
    const p = setup(job("queued", { recomposing: true }),
      (n) => job(states[n - 1], { recomposing: n < 4 }));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(p.getJob).toHaveBeenCalledTimes(4);
    expect(p.getSummary).toHaveBeenCalledTimes(2); // queued->running y running->done
    expect(vi.getTimerCount()).toBe(0);
  });

  it("la función de parada detiene el sondeo", async () => {
    const p = setup(job("running"), () => job("running"));
    await vi.advanceTimersByTimeAsync(5_000);
    expect(p.getJob).toHaveBeenCalledTimes(2);
    p.stop();
    await vi.advanceTimersByTimeAsync(20_000);
    expect(p.getJob).toHaveBeenCalledTimes(2);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("un error se notifica y el sondeo continúa", async () => {
    const getJob = vi.fn().mockRejectedValueOnce(new Error("caído")).mockResolvedValue(job("running"));
    const onError = vi.fn();
    const stop = startJobPolling({
      id: 1, initialJob: job("running"), getJob, getSummary: vi.fn(), onJob: vi.fn(), onSummary: vi.fn(), onError,
    });
    await vi.advanceTimersByTimeAsync(5_000);
    expect(onError).toHaveBeenCalledWith("caído");
    expect(getJob).toHaveBeenCalledTimes(2);
    stop();
  });

  it("shouldReloadSummary", () => {
    expect(shouldReloadSummary(job("running"), job("running"))).toBe(false);
    expect(shouldReloadSummary(job("running"), job("done"))).toBe(true);
    expect(shouldReloadSummary(job("running", { recomposing: true }), job("running"))).toBe(true);
    expect(shouldReloadSummary(job("running"), job("running", { recomposing: true }))).toBe(false);
  });
});
