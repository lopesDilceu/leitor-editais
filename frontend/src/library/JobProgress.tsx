import type { EditalDocument } from "../api/client";

export function JobProgress({ job }: { job: EditalDocument["job"] }) {
  if (job.status === "queued") {
    return <p className="text-ink-soft">Na fila para leitura.</p>;
  }
  const label = job.stage || "Preparando a leitura";
  // O OCR não informa página a página: a barra fica sem valor definido.
  const measurable = job.total > 0 && job.done > 0;
  return (
    <div>
      <p className="text-ink-soft tabular-nums">
        {label}
        {job.total > 0 && (measurable ? `: ${job.done} de ${job.total}` : ` (${job.total})`)}
      </p>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={job.total || undefined}
        aria-valuenow={measurable ? job.done : undefined}
        className="mt-2 h-1.5 overflow-hidden rounded-full bg-fold"
      >
        <div
          className={`h-full origin-left bg-pen transition-transform duration-300 ${measurable ? "" : "animate-pulse"}`}
          style={{ transform: `scaleX(${measurable ? job.done / job.total : 1})` }}
        />
      </div>
    </div>
  );
}
