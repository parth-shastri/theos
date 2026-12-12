import { useWorkspace } from "../state/WorkspaceContext";
import { ConversationActions } from "./Conversation";
import { Icon } from "./Primitives";

export default function WorkspaceHeader({ unread }) {
  const {
    agentName,
    chat,
    view,
    mobile,
    sidebarOpen,
    setSidebarOpen,
    navigate,
    setWorkspacePanel,
    setPanelHeadingHost,
    me,
    browserPanel,
    setBrowserPanel,
    browserTarget,
    inspectorOpen,
    setInspectorOpen,
  } = useWorkspace();
  const inChat = view === "chat-view";

  return (
    <header className="focus-header" inert={mobile && sidebarOpen}>
      {mobile && (
        <button
          id="toggle-sidebar"
          type="button"
          className="icon-button focus-button"
          aria-label="Toggle conversation sidebar"
          aria-expanded={sidebarOpen}
          aria-controls="sidebar"
          title="Conversations"
          onClick={() => {
            setInspectorOpen(false);
            setWorkspacePanel(null);
            setSidebarOpen((value) => !value);
          }}
        >
          <Icon name="sidebar" />
        </button>
      )}
      {inChat ? (
        <>
          <h1 id="session-title" title={chat.title}>
            {chat.title}
          </h1>
          <div className="focus-header-actions">
            {me?.browser && (
              <button
                type="button"
                className="icon-button focus-button"
                aria-label="Show browser"
                title="Browser"
                aria-expanded={browserPanel === (browserTarget || chat.id)}
                aria-controls="conversation-browser"
                onClick={() =>
                  setBrowserPanel(
                    browserPanel === (browserTarget || chat.id)
                      ? null
                      : browserTarget || chat.id,
                  )
                }
              >
                <Icon name="globe" />
              </button>
            )}
            <button
              id="toggle-context-inspector"
              type="button"
              className="icon-button focus-button"
              aria-label="Toggle context inspector"
              aria-expanded={inspectorOpen}
              aria-controls="context-inspector"
              title="Context, files, and activity"
              onClick={() => {
                setSidebarOpen(false);
                setWorkspacePanel(null);
                setInspectorOpen((value) => !value);
              }}
            >
              <Icon name="inspector" />
            </button>
            <button
              id="notifications-button"
              type="button"
              className="icon-button focus-button"
              aria-label={
                unread ? `Notifications, ${unread} unread` : "Notifications"
              }
              title="Notifications"
              onClick={() => navigate("notifications-view")}
            >
              <Icon name="bell" />
              {unread > 0 && (
                <span className="notification-count" aria-hidden="true">
                  {unread > 99 ? "99+" : unread}
                </span>
              )}
            </button>
            <ConversationActions />
          </div>
        </>
      ) : mobile ? (
        <div className="focus-panel-heading" ref={setPanelHeadingHost} />
      ) : (
        <span className="focus-workspace-name">{agentName}</span>
      )}
    </header>
  );
}
