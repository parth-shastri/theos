"use client";

import { useCallback, useEffect, useId, useState } from "react";
import { useWorkspace } from "../state/WorkspaceContext";
import { useInspector } from "../hooks/useInspector";
import {
  activeTask,
  contextMetrics,
  elapsedLabel,
  fileState,
  taskStatus,
  tokenLabel,
} from "../state/inspector";
import { Dialog, Glass, Icon } from "./Primitives";

const TABS = ["Context", "Files", "Activity"];
const CATEGORY_ICONS = {
  messages: "chat",
  tools: "connection",
  system: "settings",
  skills: "skills",
  memory: "memory",
  files: "attach",
  other: "window",
};
const dateLabel = (value) =>
  value
    ? new Date(value * 1000).toLocaleString(undefined, {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "Date unavailable";

function ContextView({ context }) {
  if (!context)
    return (
      <div className="inspector-empty">
        <Icon name="memory" />
        <h3>No request snapshot yet</h3>
        <p>
          Context appears after this conversation sends its next model request.
          Earlier chats keep their saved history.
        </p>
      </div>
    );
  const metrics = contextMetrics(context);
  const estimated = context.count_method !== "reported";
  return (
    <>
      <div className="inspector-model">
        <span>
          <Icon name="memory" />
          {context.model}
        </span>
        <span className="inspector-secondary">Latest request</span>
      </div>
      <div className="inspector-meter-heading">
        <span className="inspector-meter-value">
          {metrics.usedPercent === null ? "—" : metrics.usedPercent.toFixed(1)}
          <small>% used</small>
        </span>
        <span className="inspector-numeric inspector-secondary">
          {tokenLabel(metrics.input, estimated, false)} /{" "}
          {tokenLabel(metrics.capacity)}
        </span>
      </div>
      <div
        className="inspector-meter"
        role="img"
        aria-label={`${tokenLabel(metrics.input, estimated, false)} input tokens; ${tokenLabel(metrics.capacity, false, false)} context capacity; ${tokenLabel(metrics.reserved, false, false)} reserved for output`}
      >
        <span
          className="inspector-meter-used"
          style={{ width: `${metrics.usedWidth}%` }}
        />
        <span
          className="inspector-meter-reserved"
          style={{ width: `${metrics.reservedWidth}%` }}
        />
      </div>
      <div className="inspector-meter-caption">
        <span>
          {tokenLabel(metrics.free)} free · {tokenLabel(metrics.reserved)}{" "}
          output reserved
        </span>
        <span>{estimated ? "Estimated total" : "Reported total"}</span>
      </div>
      <div className="inspector-breakdown">
        {(context.categories || []).map((category) => (
          <details className="inspector-category" key={category.id}>
            <summary>
              <span className="inspector-category-name">
                <Icon name={CATEGORY_ICONS[category.id] || "window"} />
                {category.label}
              </span>
              <span className="inspector-numeric">
                {tokenLabel(category.tokens, category.method !== "reported")}
              </span>
              <Icon name="chevron" />
            </summary>
            <div className="inspector-category-sources">
              {category.sources?.length ? (
                category.sources.map((source) => (
                  <div className="inspector-source" key={source.id}>
                    <span>
                      <span>{source.label}</span>
                      <small>{source.detail || source.representation}</small>
                    </span>
                    <span className="inspector-numeric">
                      {tokenLabel(source.tokens, true)}
                    </span>
                  </div>
                ))
              ) : (
                <p>No individual source breakdown was recorded.</p>
              )}
            </div>
          </details>
        ))}
      </div>
      <p className="inspector-note">
        <Icon name="alert" />
        Category counts are estimates. Cached tokens still occupy context.
      </p>
      <div className="inspector-explanation">
        <Icon name="storage" />
        <div>
          <h3>What the model can see</h3>
          <p>
            This snapshot describes the latest submitted request. Compaction can
            replace earlier content with a summary.
          </p>
        </div>
      </div>
      <div className="inspector-explanation">
        <Icon name="branch" />
        <div>
          <h3>Each task has its own context</h3>
          <p>
            Delegate usage is separate from this conversation’s context meter.
          </p>
        </div>
      </div>
      {context.capacity_source && (
        <p className="inspector-secondary inspector-capacity-source">
          Capacity source: {context.capacity_source.replaceAll("_", " ")}
        </p>
      )}
    </>
  );
}

function FilesView({ files }) {
  const [selected, setSelected] = useState(null);
  const file = files.find((item) => item.id === selected);
  return (
    <>
      <div className="inspector-section-title">
        <h3>Files & sources</h3>
        <span>{files.length} recorded</span>
      </div>
      {!files.length && (
        <div className="inspector-empty">
          <Icon name="attach" />
          <h3>No files recorded</h3>
          <p>
            Conversation attachments and identifiable loaded resources appear
            here. Workspace files are available only after being added to this
            conversation.
          </p>
        </div>
      )}
      <div className="inspector-file-list">
        {files.map((item) => (
          <button
            className="inspector-file"
            type="button"
            key={item.id}
            aria-pressed={item.id === selected}
            onClick={() => setSelected(item.id)}
          >
            <Icon
              name={
                item.media_type?.startsWith("image/")
                  ? "image"
                  : item.representation === "output"
                    ? "output"
                    : "file"
              }
            />
            <span>
              <strong>{item.name}</strong>
              <small>{fileState(item)}</small>
            </span>
            <span className="inspector-file-count">
              {item.tokens === null || item.tokens === undefined
                ? ""
                : tokenLabel(item.tokens, true)}
            </span>
          </button>
        ))}
      </div>
      {file && (
        <section className="inspector-file-detail" aria-live="polite">
          <span className="inspector-eyebrow">Source details</span>
          <h3>{file.name}</h3>
          <p>{file.detail || fileState(file)}</p>
          <dl>
            <div>
              <dt>Representation</dt>
              <dd>{fileState(file)}</dd>
            </div>
            {file.size !== null && file.size !== undefined && (
              <div>
                <dt>File size</dt>
                <dd>{new Intl.NumberFormat().format(file.size)} bytes</dd>
              </div>
            )}
            <div>
              <dt>Context tokens</dt>
              <dd>{tokenLabel(file.tokens, true)}</dd>
            </div>
          </dl>
          {file.url && /^\/api\/files\/[a-zA-Z0-9_-]+$/.test(file.url) && (
            <a className="inspector-download" href={file.url} download>
              <Icon name="output" />
              Download file
            </a>
          )}
        </section>
      )}
      {files.length > 0 && (
        <p className="inspector-note">
          <Icon name="alert" />A file reference does not mean its full contents
          are in context.
        </p>
      )}
    </>
  );
}

function TaskCard({ task, now }) {
  return (
    <article className={`inspector-task inspector-task-${task.status}`}>
      <div className="inspector-task-heading">
        <span className="inspector-task-orb" />
        <h3>{task.name}</h3>
        <span className="inspector-numeric">{elapsedLabel(task, now)}</span>
      </div>
      <p className="inspector-task-phase">
        <Icon
          name={task.status === "waiting_for_approval" ? "lock" : "branch"}
        />
        {task.phase || taskStatus(task.status)}
      </p>
      <div className="inspector-task-meta">
        <span>{taskStatus(task.status)}</span>
        <span>
          {task.kind === "delegate"
            ? "Research delegate"
            : task.channel || "Conversation"}
        </span>
      </div>
    </article>
  );
}

function ActivityView({ tasks, sessionId, now }) {
  const current = tasks.filter((task) => task.session_id === sessionId);
  const running = current.filter(activeTask);
  const finished = current.filter((task) => !activeTask(task));
  const other = tasks.filter((task) => task.session_id !== sessionId);
  return (
    <>
      <div className="inspector-section-title">
        <h3>
          {running.length} active {running.length === 1 ? "task" : "tasks"}
        </h3>
        <span>This conversation</span>
      </div>
      {running.map((task) => (
        <TaskCard task={task} now={now} key={task.id} />
      ))}
      {!current.length && (
        <div className="inspector-empty">
          <Icon name="activity" />
          <h3>No recorded activity</h3>
          <p>
            Active turns and research delegates will appear here when work
            starts.
          </p>
        </div>
      )}
      {finished.length > 0 && (
        <details className="inspector-finished">
          <summary>
            <Icon name="chevron" />
            {finished.length} finished{" "}
            {finished.length === 1 ? "task" : "tasks"}
          </summary>
          {finished.map((task) => (
            <TaskCard task={task} now={now} key={task.id} />
          ))}
        </details>
      )}
      <div className="inspector-section-title inspector-other-heading">
        <h3>Other activity</h3>
        <span>Your workspace</span>
      </div>
      {other.map((task) => (
        <TaskCard task={task} now={now} key={task.id} />
      ))}
      {!other.length && (
        <p className="inspector-secondary">No other recorded activity.</p>
      )}
    </>
  );
}

export default function ContextInspector() {
  const { agentName, me, chat, view, inspectorOpen, setInspectorOpen, json } =
    useWorkspace();
  const enabled = inspectorOpen && view === "chat-view" && !!me;
  const state = useInspector({
    owner: me?.id,
    sessionId: chat.id,
    enabled,
    json,
  });
  const [tab, setTab] = useState("Context");
  const [drawer, setDrawer] = useState(true);
  const [now, setNow] = useState(Date.now);
  const prefix = useId();
  const close = useCallback(() => {
    setInspectorOpen(false);
    requestAnimationFrame(() =>
      document.getElementById("toggle-context-inspector")?.focus(),
    );
  }, [setInspectorOpen]);
  useEffect(() => {
    const media = matchMedia("(max-width: 1100px)");
    const update = () => setDrawer(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  useEffect(() => {
    if (!enabled) return;
    const keydown = (event) => {
      if (
        !event.defaultPrevented &&
        event.key === "Escape" &&
        !document.querySelector("dialog[open]")
      ) {
        event.preventDefault();
        close();
      }
    };
    document.addEventListener("keydown", keydown);
    return () => document.removeEventListener("keydown", keydown);
  }, [enabled, close]);
  const ticking =
    enabled && tab === "Activity" && state?.data?.tasks?.some(activeTask);
  useEffect(() => {
    if (!ticking) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [ticking]);
  if (!enabled) return null;
  const data = state?.data;
  const tasks = data?.tasks || [];
  const activeCount = tasks.filter(
    (task) => task.session_id === chat.id && activeTask(task),
  ).length;
  const content = (
    <>
      <header className="inspector-heading">
        <div className="inspector-brand">
          <Icon name="memory" />
          <span>{agentName}</span>
        </div>
        <div className="inspector-title">
          <h2 id={`${prefix}-title`}>Workspace context</h2>
          <button
            type="button"
            className="icon-button"
            aria-label="Close context inspector"
            onClick={close}
          >
            <Icon name="close" />
          </button>
        </div>
        <p title={chat.title}>{chat.title}</p>
      </header>
      <div
        className="inspector-tabs"
        role="tablist"
        aria-label="Context inspector views"
      >
        {TABS.map((name, index) => (
          <button
            type="button"
            role="tab"
            key={name}
            id={`${prefix}-${name}-tab`}
            aria-controls={`${prefix}-${name}-panel`}
            aria-selected={name === tab}
            tabIndex={name === tab ? 0 : -1}
            onClick={() => setTab(name)}
            onKeyDown={(event) => {
              if (
                !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)
              )
                return;
              event.preventDefault();
              const next =
                event.key === "Home"
                  ? 0
                  : event.key === "End"
                    ? TABS.length - 1
                    : (index +
                        (event.key === "ArrowRight" ? 1 : -1) +
                        TABS.length) %
                      TABS.length;
              setTab(TABS[next]);
              document.getElementById(`${prefix}-${TABS[next]}-tab`)?.focus();
            }}
          >
            {name}
            {name === "Activity" && activeCount > 0 && (
              <span className="inspector-tab-count">{activeCount}</span>
            )}
          </button>
        ))}
      </div>
      <div className="inspector-scroll">
        {state?.error && (
          <p className="inspector-refresh-error" role="status">
            {state.error}
            {data
              ? " Showing the last received snapshot."
              : " Retrying automatically."}
          </p>
        )}
        {!data && !state?.error && (
          <p className="inspector-loading" role="status">
            <Icon name="loading" />
            Loading workspace context…
          </p>
        )}
        {TABS.map((name) => (
          <section
            key={`${me.id}:${chat.id}:${name}`}
            id={`${prefix}-${name}-panel`}
            role="tabpanel"
            aria-labelledby={`${prefix}-${name}-tab`}
            hidden={tab !== name}
          >
            {data &&
              (name === "Context" ? (
                <ContextView context={data.context} />
              ) : name === "Files" ? (
                <FilesView files={data.files || []} />
              ) : (
                <ActivityView tasks={tasks} sessionId={chat.id} now={now} />
              ))}
          </section>
        ))}
      </div>
      <footer className="inspector-footer">
        <span>
          <Icon name="lock" />
          Only your workspace
        </span>
        <span>
          {data?.context
            ? dateLabel(data.context.created_at)
            : "No request snapshot"}
        </span>
      </footer>
    </>
  );
  return drawer ? (
    <Dialog
      id="context-inspector"
      className="context-inspector inspector-drawer"
      open
      onClose={close}
      aria-labelledby={`${prefix}-title`}
    >
      {content}
    </Dialog>
  ) : (
    <Glass
      as="aside"
      id="context-inspector"
      className="context-inspector"
      aria-labelledby={`${prefix}-title`}
    >
      {content}
    </Glass>
  );
}
