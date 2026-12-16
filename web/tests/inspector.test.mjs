import test from "node:test";
import assert from "node:assert/strict";
import {
  contextMetrics,
  elapsedLabel,
  fileState,
  tokenLabel,
  activeTask,
  taskStatus,
} from "../src/state/inspector.js";

test("context meter distinguishes missing counts, zero usage, and exhausted capacity", () => {
  assert.equal(contextMetrics(null).usedPercent, null);
  assert.equal(
    contextMetrics({ capacity: 0, input_tokens: 0 }).usedPercent,
    null,
  );
  assert.equal(
    contextMetrics({ capacity: 100, input_tokens: 0, reserved_output: 20 })
      .free,
    80,
  );
  const over = contextMetrics({
    capacity: 100,
    input_tokens: 120,
    reserved_output: 20,
  });
  assert.equal(over.usedPercent, 120);
  assert.equal(over.usedWidth, 100);
  assert.equal(over.reservedWidth, 0);
  assert.equal(over.free, 0);
  assert.equal(
    contextMetrics({ capacity: 100, input_tokens: 90, reserved_output: 20 })
      .reservedWidth,
    10,
  );
  assert.equal(contextMetrics({ capacity: 100, input_tokens: 90 }).free, null);
  assert.equal(tokenLabel(null), "Unavailable");
  assert.equal(tokenLabel(NaN), "Unavailable");
  assert.equal(tokenLabel(0, true), "~0");
  assert.equal(
    tokenLabel(24001, false, false),
    new Intl.NumberFormat().format(24001),
  );
});

test("activity and file labels preserve uncertainty and context membership", () => {
  assert.equal(activeTask({ status: "waiting_for_approval" }), true);
  assert.equal(activeTask({ status: "interrupted" }), false);
  assert.equal(taskStatus("unknown"), "Outcome unknown");
  assert.equal(fileState({ representation: "reference" }), "Reference only");
  assert.equal(fileState({ representation: "output" }), "Output, not loaded");
  assert.equal(fileState({ representation: "image" }), "Image in context");
  assert.equal(
    elapsedLabel({ started_at: 100, finished_at: 165 }, 300000),
    "1m 5s",
  );
  assert.equal(elapsedLabel({ started_at: 100 }, 99000), "0s");
  assert.equal(elapsedLabel({}, 300000), "");
});
