const number = (value) =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;

export function contextMetrics(context) {
  const capacity =
    number(context?.capacity) && context.capacity > 0 ? context.capacity : null;
  const input = number(context?.input_tokens) ? context.input_tokens : null;
  const reserved = number(context?.reserved_output)
    ? context.reserved_output
    : null;
  const usedPercent =
    capacity && input !== null ? (input / capacity) * 100 : null;
  const remaining =
    capacity && input !== null ? Math.max(0, capacity - input) : null;
  return {
    capacity,
    input,
    reserved,
    usedPercent,
    usedWidth: usedPercent === null ? 0 : Math.min(100, usedPercent),
    reservedWidth:
      capacity && remaining !== null && reserved !== null
        ? (Math.min(remaining, reserved) / capacity) * 100
        : 0,
    free:
      remaining !== null && reserved !== null
        ? Math.max(0, remaining - reserved)
        : null,
  };
}

export function tokenLabel(value, estimated = false, compact = true) {
  if (!number(value)) return "Unavailable";
  return `${estimated ? "~" : ""}${new Intl.NumberFormat(undefined, {
    notation: compact && value >= 10000 ? "compact" : "standard",
    maximumFractionDigits: compact && value >= 10000 ? 1 : 0,
  }).format(value)}`;
}

export const activeTask = (task) =>
  ["queued", "running", "waiting_for_approval", "waiting"].includes(
    task.status,
  );

export function taskStatus(status) {
  return (
    {
      queued: "Queued",
      running: "Running",
      waiting: "Waiting",
      waiting_for_approval: "Awaiting approval",
      completed: "Completed",
      failed: "Failed",
      cancelled: "Cancelled",
      interrupted: "Interrupted",
      unknown: "Outcome unknown",
      not_started: "Not started",
      partial: "Partially completed",
      budget_exhausted: "Call limit reached",
      uncertain: "Outcome uncertain",
      expired: "Approval expired",
      resolved: "Approval resolved",
    }[status] || "Unknown"
  );
}

export function elapsedLabel(task, now) {
  if (!number(task.started_at)) return "";
  const end = number(task.finished_at) ? task.finished_at * 1000 : now;
  const seconds = Math.max(
    0,
    Math.floor((end - task.started_at * 1000) / 1000),
  );
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  return minutes < 60
    ? `${minutes}m ${seconds % 60}s`
    : `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

export function fileState(file) {
  return (
    {
      image: "Image in context",
      excerpt: "Excerpt in context",
      full: "Content in context",
      reference: "Reference only",
      available: "Available, not loaded",
      output: "Output, not loaded",
      summary: "Represented by a summary",
    }[file.representation] || "Available, not loaded"
  );
}
