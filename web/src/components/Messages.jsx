"use client";
import {
  createContext,
  memo,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { useWorkspace } from "../state/WorkspaceContext";
import { conversationEntries } from "../state/chat";
import Markdown, { markdownText } from "./Markdown";
import OpenUIAnswer from "./OpenUIAnswer";
import TechnicalIllustration from "./TechnicalIllustration";
import { Icon } from "./Primitives";
import { reasoningForDisplay } from "./reasoning-language";
import ChatSetup, { ChatAccountSetup } from "./ChatSetup";

const SpeechContext = createContext(null);
export function SpeechProvider({ children }) {
  const active = useRef(null);
  useEffect(() => {
    const stop = () => active.current?.stop();
    window.addEventListener("pagehide", stop);
    return () => {
      stop();
      window.removeEventListener("pagehide", stop);
    };
  }, []);
  return (
    <SpeechContext.Provider value={active}>{children}</SpeechContext.Provider>
  );
}
function SpeechButton({ source, sessionId, autoPlay }) {
  const { api, json, showError, status } = useWorkspace();
  const active = useContext(SpeechContext);
  const [playback, setPlayback] = useState("ready");
  const player = useRef(null),
    alive = useRef(false),
    lastAutoPlay = useRef(null);
  const text = markdownText(source);
  const tooLong = text.length > 12000;
  useEffect(() => {
    alive.current = true;
    const request = new AbortController();
    const control = {
      request,
      audio: null,
      url: null,
      stop() {
        if (active.current === control) active.current = null;
        if (control.audio) {
          control.audio.pause();
          control.audio.currentTime = 0;
        }
        if (alive.current) setPlayback("ready");
      },
    };
    player.current = control;
    return () => {
      alive.current = false;
      request.abort();
      control.stop();
      if (control.audio) {
        control.audio.onended =
          control.audio.onpause =
          control.audio.onerror =
            null;
        control.audio.removeAttribute("src");
        control.audio.load();
      }
      if (control.url) URL.revokeObjectURL(control.url);
    };
  }, [text, sessionId, active]);
  const play = async () => {
    const control = player.current;
    if (!control || tooLong) return;
    if (active.current === control) return control.stop();
    setPlayback("loading");
    try {
      if (!control.audio) {
        const result = await json("/api/audio/speech", {
          method: "POST",
          body: { text, session_id: sessionId },
          signal: control.request.signal,
        });
        const response = await api("/api/files/" + result.file_id, {
          signal: control.request.signal,
        });
        const blob = await response.blob();
        if (control.request.signal.aborted) return;
        control.url = URL.createObjectURL(blob);
        control.audio = new Audio(control.url);
        control.audio.onended = control.audio.onpause = () => {
          if (control.audio.paused || control.audio.ended) control.stop();
        };
        control.audio.onerror = () => {
          control.stop();
          control.audio.removeAttribute("src");
          control.audio.load();
          control.audio = null;
          URL.revokeObjectURL(control.url);
          control.url = null;
          if (alive.current)
            showError(
              new Error(
                "Audio playback failed. Select Read aloud to try again.",
              ),
            );
        };
      }
      if (control.request.signal.aborted) return;
      active.current?.stop();
      active.current = control;
      setPlayback("playing");
      await control.audio.play();
      if (control.request.signal.aborted || active.current !== control)
        control.stop();
    } catch (error) {
      control.stop();
      if (control.request.signal.aborted) return;
      if (error.name === "NotAllowedError")
        status("Audio is ready. Select Read aloud to listen.");
      else showError(error);
    }
  };
  useEffect(() => {
    if (autoPlay && lastAutoPlay.current !== autoPlay && !tooLong) {
      lastAutoPlay.current = autoPlay;
      play();
    }
  }, [autoPlay]);
  const label =
    playback === "loading"
      ? "Preparing audio"
      : playback === "playing"
        ? "Stop playback"
        : tooLong
          ? "Speech supports replies up to 12,000 characters."
          : "Read aloud";
  return (
    <div className="speech-control">
      <button
        type="button"
        className={
          "icon-button speech-button" +
          (playback === "playing" ? " is-playing" : "")
        }
        disabled={tooLong || playback === "loading"}
        aria-busy={playback === "loading" ? true : undefined}
        aria-label={label}
        title={label}
        onClick={play}
      >
        <Icon
          name={
            playback === "loading"
              ? "loading"
              : playback === "playing"
                ? "stop"
                : "speaker"
          }
        />
      </button>
    </div>
  );
}
function Metadata({ entry }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!entry.streaming) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 200);
    return () => clearInterval(timer);
  }, [entry.streaming, entry.started]);
  const display = entry.display || {},
    usage = entry.usage || {};
  const parts = [];
  const tokens = usage.output_tokens;
  const reported =
    tokens > 0 || usage.input_tokens > 0 || usage.total_tokens > 0;
  if (reported && Number.isInteger(tokens) && tokens >= 0)
    parts.push(
      <span
        className="token-count"
        key="tokens"
        title="Output tokens reported by the provider, including reasoning when applicable."
      >
        {tokens.toLocaleString()} tokens
      </span>,
    );
  else if (entry.role === "assistant")
    parts.push(
      <span
        className="token-count"
        key="tokens"
        title="Estimated from streamed text and reasoning. Provider usage may include additional tokens."
      >
        ~
        {Math.ceil(
          ((entry.text || "").length + (entry.reasoning || "").length) / 4,
        ).toLocaleString()}{" "}
        tokens
      </span>,
    );
  const duration = entry.streaming
    ? Math.max(0, now - entry.started)
    : display.duration_ms;
  if (Number.isFinite(duration))
    parts.push(
      <span
        className="generation-time"
        key="duration"
        title="Time spent generating this message."
      >
        {duration < 60000
          ? (duration / 1000).toFixed(1) + "s"
          : Math.floor(duration / 60000) +
            "m " +
            String(Math.floor((duration % 60000) / 1000)).padStart(2, "0") +
            "s"}
      </span>,
    );
  if (Number.isFinite(display.created_at)) {
    const date = new Date(display.created_at * 1000);
    const values = Object.fromEntries(
      new Intl.DateTimeFormat(undefined, {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
      })
        .formatToParts(date)
        .map((part) => [part.type, part.value]),
    );
    parts.push(
      <time
        key="date"
        dateTime={date.toISOString()}
        title={date.toLocaleString(undefined, {
          dateStyle: "full",
          timeStyle: "long",
        })}
      >
        {values.day +
          " " +
          values.month +
          " " +
          values.year +
          " " +
          values.hour +
          ":" +
          values.minute}
      </time>,
    );
  }
  return (
    <div className="message-meta" hidden={!parts.length}>
      {parts.flatMap((part, index) =>
        index
          ? [
              <span
                className="meta-separator"
                aria-hidden="true"
                key={"separator-" + index}
              >
                ·
              </span>,
              part,
            ]
          : [part],
      )}
    </div>
  );
}
const ChatMessage = memo(function ChatMessage({
  entry,
  agentName,
  sessionId,
  speech,
  autoPlay,
}) {
  return (
    <article
      className={
        "message " + (entry.role === "workspace" ? "system" : entry.role)
      }
    >
      <div className="role">
        {entry.role === "assistant"
          ? agentName
          : entry.role === "workspace"
            ? "Workspace"
            : "You"}
      </div>
      {entry.role === "assistant" ? (
        entry.format === "openui-lang" ? (
          <OpenUIAnswer
            entry={entry}
            sessionId={sessionId}
            renderSpeech={
              speech
                ? (summary) => (
                    <SpeechButton
                      source={summary}
                      sessionId={sessionId}
                      autoPlay={autoPlay}
                    />
                  )
                : null
            }
          />
        ) : (
          <Markdown className="body" source={entry.text} />
        )
      ) : (
        <div className="body">
          {entry.text}
          {entry.images
            ?.filter((image) => image.url.startsWith("data:image/"))
            .map((image, index) => (
              <img
                src={image.url}
                alt={image.filename || "Attached image"}
                key={index}
              />
            ))}
        </div>
      )}
      <div className="message-footer">
        {speech &&
          entry.role === "assistant" &&
          entry.format !== "openui-lang" &&
          !entry.streaming &&
          !!markdownText(entry.text) && (
            <SpeechButton
              source={entry.text}
              sessionId={sessionId}
              autoPlay={autoPlay}
            />
          )}
        <Metadata entry={entry} />
      </div>
    </article>
  );
});
function FileDownload({ entry }) {
  const { api, perform } = useWorkspace();
  const [download, setDownload] = useState(null);
  const anchor = useRef(null);
  useEffect(() => {
    if (!download) return;
    anchor.current.click();
    const timer = setTimeout(() => setDownload(null), 1000);
    return () => {
      clearTimeout(timer);
      URL.revokeObjectURL(download);
    };
  }, [download]);
  if (entry.illustration)
    return <TechnicalIllustration fileId={entry.file_id} />;
  return (
    <>
      <button
        onClick={() =>
          perform(async () => {
            const response = await api("/api/files/" + entry.file_id);
            setDownload(URL.createObjectURL(await response.blob()));
          })
        }
      >
        {"↓ " + (entry.name || "Download file")}
      </button>
      {download && (
        <a
          href={download}
          download={entry.name || "file"}
          ref={anchor}
          hidden
        />
      )}
    </>
  );
}

const toolLabels = new Map([
  ["calendar_list_events", ["Read calendar events", "Reading calendar events"]],
  ["calendar_get_event", ["Read calendar event", "Reading calendar event"]],
  [
    "calendar_free_busy",
    ["Checked calendar availability", "Checking calendar availability"],
  ],
  ["web_search", ["Searched the web", "Searching the web"]],
  ["run_command", ["Ran command", "Running command"]],
  ["execute_code", ["Ran Python code", "Running Python code"]],
]);

function ToolActivity({ entry, running }) {
  const { name, status } = entry;
  const started = ["running", "started"].includes(status);
  const active = running && started;
  const label = name.replace(/[_-]+/g, " ");
  const [finished, inProgress] = toolLabels.get(name) || [
    `Ran ${label}`,
    `Running ${label}`,
  ];
  const action = active
    ? inProgress
    : status === "completed"
      ? finished
      : label[0]?.toUpperCase() + label.slice(1);
  const unfinished = started || status === "queued" || status === "approved";
  const outcome =
    !active && status !== "completed"
      ? !running && unfinished
        ? "unresolved"
        : status.replaceAll("_", " ")
      : "";
  const icon = name.startsWith("calendar_")
    ? "calendar"
    : name.includes("search")
      ? "search"
      : ["run_command", "execute_code", "browser"].includes(name)
        ? "sandbox"
        : "settings";
  const hasDetails = entry.arguments !== null || entry.content !== null;
  const row = (
    <>
      <Icon name={icon} />
      <span>
        {action}
        {outcome && <span className="tool-outcome"> · {outcome}</span>}
      </span>
    </>
  );
  if (!hasDetails) return <div className="tool-action">{row}</div>;
  return (
    <details className="tool-activity">
      <summary className="tool-action">
        {row}
        <Icon name="chevron" className="activity-chevron" />
      </summary>
      <div className="tool-activity-details">
        {entry.arguments !== null && (
          <>
            <strong>Inputs</strong>
            <pre className="tool-inputs">
              {JSON.stringify(entry.arguments, null, 2)}
            </pre>
          </>
        )}
        {entry.content !== null && (
          <>
            <strong>Result</strong>
            <pre className="tool-result">{entry.content}</pre>
          </>
        )}
      </div>
    </details>
  );
}

function TurnActivity({ entry }) {
  const { rows, durationMs, running } = entry;
  const [expanded, setExpanded] = useState(false);
  const seconds = Math.round(durationMs / 100) / 10;
  const duration =
    seconds < 60
      ? `${seconds} s`
      : `${Math.floor(seconds / 60)}m ${Math.floor(seconds % 60)}s`;
  const label = Number.isFinite(seconds)
    ? `Thought for ${duration}`
    : "Thought";
  if (!running && !rows.length)
    return (
      <div className="turn-activity">
        <span className="thinking-status thinking-label">{label}</span>
      </div>
    );
  return (
    <details
      className={"turn-activity" + (running ? " is-thinking" : "")}
      open={running || expanded}
      onToggle={(event) => {
        if (!running) setExpanded(event.currentTarget.open);
      }}
    >
      <summary
        tabIndex={running ? -1 : undefined}
        onClick={(event) => {
          if (running) event.preventDefault();
        }}
      >
        {running ? (
          <span className="thinking-status" role="status">
            <span className="thinking-orb" aria-hidden="true" />
            <span className="thinking-label">Thinking…</span>
          </span>
        ) : (
          <>
            <Icon name="chevron" className="activity-chevron" />
            <span className="thinking-label">{label}</span>
          </>
        )}
      </summary>
      {rows.length > 0 && (
        <ol className="turn-activity-rows" aria-label="Turn activity">
          {rows.map((row) => (
            <li key={row.id}>
              {row.kind === "tool" ? (
                <ToolActivity entry={row} running={running} />
              ) : row.kind === "compaction" ? (
                <span role="status">{row.text}</span>
              ) : (
                <Markdown
                  className="thinking-body"
                  source={reasoningForDisplay(row.reasoning)}
                />
              )}
            </li>
          ))}
        </ol>
      )}
    </details>
  );
}

export function MessageList({ scrollRef, onScroll, children }) {
  const {
    chat,
    agentName,
    me,
    brand,
    editDraft,
    autoPlay,
    journey,
    accountSetup,
    browserPanel,
    browserTarget,
  } = useWorkspace();
  const entries = conversationEntries(chat.entries);
  // Keep the live browser within the latest exchange, before its answer. A stable
  // sibling key preserves the native stream while new messages arrive.
  const lastQuestion = entries.findLastIndex(
    (entry) => entry.kind === "message" && entry.role === "user",
  );
  const answer = entries.findIndex(
    (entry, index) =>
      index > lastQuestion &&
      entry.kind === "message" &&
      entry.role === "assistant",
  );
  const browserIndex = answer < 0 ? entries.length : answer;
  const rows = entries.map((entry) =>
    entry.kind === "message" ? (
      <ChatMessage
        key={chat.revision + "-" + entry.id}
        entry={entry}
        agentName={agentName}
        sessionId={chat.id}
        speech={me?.voice.tts}
        autoPlay={
          autoPlay?.sessionId === chat.id && entry.id === chat.lastAnswer
            ? autoPlay.request
            : null
        }
      />
    ) : entry.kind === "file" ? (
      <FileDownload entry={entry} key={chat.revision + "-" + entry.id} />
    ) : (
      <TurnActivity entry={entry} key={chat.revision + "-" + entry.id} />
    ),
  );
  rows.splice(
    browserIndex,
    0,
    <div className="browser-inline-slot" key="live-browser">
      {children}
    </div>,
  );
  return (
    <SpeechProvider>
      <div
        id="messages"
        role="log"
        aria-label="Conversation"
        tabIndex={0}
        aria-live="polite"
        ref={scrollRef}
        onScroll={onScroll}
      >
        <ChatSetup />
        <ChatAccountSetup />
        {!entries.length &&
          browserPanel !== (browserTarget || chat.id) &&
          !journey?.needed &&
          !journey?.pending_task &&
          accountSetup?.sessionId !== chat.id && (
            <div className="empty">
              <img className="mark" src={brand} alt="" data-brand="" />
              <span className="eyebrow">A little space to think</span>
              <h1>What’s on your mind?</h1>
              <p>
                Ask a question, make a plan, or work through an idea. Your next
                step starts here.
              </p>
              <div className="conversation-starters">
                {[
                  ["skills", "Make a plan", "Help me make a plan for "],
                  ["search", "Explore a topic", "Help me understand "],
                  [
                    "attach",
                    "Work with a file",
                    "Help me with the file I attach. ",
                  ],
                ].map(([icon, label, draft]) => (
                  <button
                    type="button"
                    key={label}
                    onClick={() => editDraft(draft)}
                  >
                    <Icon name={icon} />
                    {label}
                  </button>
                ))}
              </div>
            </div>
          )}
        {rows}
        {chat.notice && (
          <p className="context-activity" role="status">
            {chat.notice}
          </p>
        )}
      </div>
    </SpeechProvider>
  );
}
function ReviewField({ field }) {
  const wide = field.kind !== "text" || field.text.includes("\n");
  return (
    <>
      <dt className={wide ? "approval-wide" : undefined}>{field.label}</dt>
      <dd className={wide ? "approval-wide" : undefined}>
        {field.kind === "markdown" ? (
          <Markdown source={field.text} />
        ) : field.kind === "code" ? (
          <pre className="approval-value">{field.text}</pre>
        ) : (
          <div className="approval-value">{field.text}</div>
        )}
        {field.hint && <small className="approval-hint">{field.hint}</small>}
      </dd>
    </>
  );
}
function ApprovalCard({ item }) {
  const { busy, approve } = useWorkspace();
  const titleId = useId();
  const groups = [],
    technical = [];
  let group = null,
    technicalGroup = null;
  for (const [index, field] of (item.review || []).entries()) {
    if (field.technical) {
      if (field.group && field.group !== technicalGroup) {
        technicalGroup = field.group;
        technical.push(
          <dt className="approval-group" key={"group-" + index}>
            {field.group}
          </dt>,
        );
      }
      technical.push(<ReviewField key={index} field={field} />);
    } else {
      if (!group || group.name !== field.group) {
        group = { name: field.group, fields: [] };
        groups.push(group);
      }
      group.fields.push(<ReviewField key={index} field={field} />);
    }
  }
  let exact = item.arguments;
  try {
    exact = JSON.stringify(JSON.parse(item.arguments), null, 2);
  } catch {}
  return (
    <article aria-labelledby={titleId} aria-busy={busy}>
      <header className="approval-heading">
        <span className="approval-status">Approval needed</span>
        <h3 className="approval-action" id={titleId}>
          {item.label || item.tool.replaceAll("_", " ")}
        </h3>
      </header>
      <div className="approval-content">
        {groups.map((group, index) => (
          <ReviewGroup group={group} key={index} />
        ))}
        {!!technical.length && (
          <details className="approval-technical">
            <summary>Exact request details</summary>
            <dl className="approval-fields">{technical}</dl>
          </details>
        )}
        <details>
          <summary>Exact tool arguments</summary>
          <pre>{exact}</pre>
        </details>
      </div>
      <footer className="approval-controls">
        <span>Applies to this request only.</span>
        <div className="approval-buttons">
          <button
            type="button"
            disabled={busy}
            onClick={() => approve(item, false)}
          >
            Deny
          </button>
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() => approve(item, true)}
          >
            Approve
          </button>
        </div>
      </footer>
    </article>
  );
}
function ReviewGroup({ group }) {
  return (
    <>
      {group.name && <h3 className="approval-group">{group.name}</h3>}
      <dl className="approval-fields">{group.fields}</dl>
    </>
  );
}
export function Approvals() {
  const { chat } = useWorkspace();
  return (
    <div id="approvals" role="region" aria-label="Pending approvals">
      {chat.approvals.map((item) => (
        <ApprovalCard item={item} key={item.id} />
      ))}
    </div>
  );
}
