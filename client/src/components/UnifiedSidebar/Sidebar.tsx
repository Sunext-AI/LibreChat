import { memo, useMemo, useCallback, lazy, Suspense } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useRecoilValue } from 'recoil';
import { SquarePen } from 'lucide-react';
import { QueryKeys } from 'librechat-data-provider';
import { Skeleton, Sidebar as SidebarIcon, Button, TooltipAnchor, useMediaQuery } from '@librechat/client';
import type { NavLink } from '~/common';
import { CLOSE_SIDEBAR_ID } from '~/components/Chat/Menus/OpenSidebar';
import { useActivePanel, DEFAULT_PANEL } from '~/Providers';
import SidePanelNav from '~/components/SidePanel/Nav';
import { useLocalize, useNewConvo, useShowMarketplace } from '~/hooks';
import { clearMessagesCache, cn } from '~/utils';
import store from '~/store';
import SearchBar from '~/components/Nav/SearchBar';

const AccountSettings = lazy(() => import('~/components/Nav/AccountSettings'));
const AgentMarketplaceButton = lazy(() => import('~/components/Nav/AgentMarketplaceButton'));

/** New Chat button in sidebar header */
const NewChatButton = memo(function NewChatButton({
  setActive,
}: {
  setActive: (id: string) => void;
}) {
  const localize = useLocalize();
  const queryClient = useQueryClient();
  const { newConversation } = useNewConvo();
  const conversation = useRecoilValue(store.conversationByIndex(0));
  const switchToHistory = useRecoilValue(store.newChatSwitchToHistory);

  const handleClick = useCallback(
    (e: React.MouseEvent<HTMLAnchorElement>) => {
      if (e.button === 0 && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        clearMessagesCache(queryClient, conversation?.conversationId);
        queryClient.invalidateQueries([QueryKeys.messages]);
        newConversation();
        if (switchToHistory) {
          setActive(DEFAULT_PANEL);
        }
      }
    },
    [queryClient, conversation?.conversationId, newConversation, switchToHistory, setActive],
  );

  return (
    <TooltipAnchor
      side="bottom"
      description={localize('com_ui_new_chat')}
      render={
        <a
          href="/c/new"
          data-testid="new-chat-button"
          aria-label={localize('com_ui_new_chat')}
          className="flex h-9 w-9 items-center justify-center rounded-lg transition-colors hover:bg-surface-hover"
          onClick={handleClick}
        >
          <SquarePen className="h-5 w-5 text-text-primary" />
        </a>
      }
    />
  );
});

/** Sidebar menu item with icon + title label */
const NavMenuItem = memo(function NavMenuItem({
  link,
  isActive,
  setActive,
  compact = false,
}: {
  link: NavLink;
  isActive: boolean;
  setActive: (id: string) => void;
  compact?: boolean;
}) {
  const localize = useLocalize();

  const handleClick = useCallback(
    (e: React.MouseEvent<HTMLButtonElement>) => {
      if (link.onClick) {
        link.onClick(e);
        return;
      }
      if (isActive) {
        // Deselect and go back to default conversations view
        setActive(DEFAULT_PANEL);
        return;
      }
      setActive(link.id);
    },
    [link, isActive, setActive],
  );

  return (
    <button
      aria-label={localize(link.title)}
      aria-pressed={isActive}
      className={cn(
        'flex w-full items-center transition-colors',
        compact ? 'gap-2 rounded-md px-2 py-1.5 text-xs' : 'gap-3 rounded-lg px-3 py-2 text-sm',
        isActive
          ? 'bg-surface-active-alt text-text-primary'
          : 'text-text-secondary hover:bg-surface-hover hover:text-text-primary',
      )}
      onClick={handleClick}
    >
      <link.icon
        className={cn('flex-shrink-0', compact ? 'h-3.5 w-3.5' : 'h-5 w-5')}
        aria-hidden="true"
      />
      <span className="truncate">{localize(link.title)}</span>
    </button>
  );
});

function Sidebar({
  links,
  expanded,
  onCollapse,
  onExpand,
  onResizeStart,
  onResizeKeyboard,
}: {
  links: NavLink[];
  expanded: boolean;
  onCollapse: () => void;
  onExpand: () => void;
  onResizeStart: (e: React.MouseEvent) => void;
  onResizeKeyboard: (direction: 'shrink' | 'grow') => void;
}) {
  const localize = useLocalize();
  const { active, setActive } = useActivePanel();
  const isSmallScreen = useMediaQuery('(max-width: 768px)');
  const showAgentMarketplace = useShowMarketplace();
  const search = useRecoilValue(store.search);

  const toggleLabel = expanded ? 'com_nav_close_sidebar' : 'com_nav_open_sidebar';
  const toggleClick = expanded ? onCollapse : onExpand;

  // Split links into top and bottom groups
  const { topLinks, bottomLinks } = useMemo(() => {
    const top: NavLink[] = [];
    const bottom: NavLink[] = [];
    for (const link of links) {
      if (link.group === 'top') {
        top.push(link);
      } else if (link.group === 'bottom') {
        bottom.push(link);
      }
    }
    return { topLinks: top, bottomLinks: bottom };
  }, [links]);

  return (
    <>
      <div className="flex h-full w-full flex-col overflow-hidden bg-surface-primary-alt">
        {/* Header: Toggle + New Chat */}
        <div className="flex flex-shrink-0 items-center justify-between border-b border-border-light px-3 py-2">
          <TooltipAnchor
            side="bottom"
            description={localize(toggleLabel)}
            render={
              <Button
                id={expanded ? CLOSE_SIDEBAR_ID : undefined}
                data-testid={expanded ? 'close-sidebar-button' : 'open-sidebar-button'}
                size="icon"
                variant="ghost"
                aria-label={localize(toggleLabel)}
                aria-expanded={expanded}
                className="h-9 w-9 rounded-lg"
                onClick={toggleClick}
              >
                <SidebarIcon aria-hidden="true" className="h-5 w-5 text-text-primary" />
              </Button>
            }
          />
          <NewChatButton setActive={setActive} />
        </div>

        {/* Marketplace & Search (Moved to TOP) */}
        <div className="flex flex-shrink-0 flex-col gap-0.5 px-2 py-2 pb-0">
          <SearchBar isSmallScreen={isSmallScreen} />
          {showAgentMarketplace && (
            <Suspense fallback={null}>
              <AgentMarketplaceButton isSmallScreen={isSmallScreen} toggleNav={onCollapse} />
            </Suspense>
          )}
        </div>

        {/* Top menu items: Bookmark, Prompt */}
        {topLinks.length > 0 && (
          <div className="flex flex-shrink-0 flex-col gap-0.5 border-b border-border-light px-2 py-2">
            {topLinks.map((link) => (
              <NavMenuItem
                key={link.id}
                link={link}
                isActive={link.id === active}
                setActive={setActive}
              />
            ))}
          </div>
        )}

        {/* Content area: ConversationsSection (default) or active panel */}
        <nav className="min-h-0 flex-1 overflow-hidden">
          <SidePanelNav links={links} />
        </nav>

        {/* Bottom menu items: Skill, Agent, Memory, Files, MCP */}
        {bottomLinks.length > 0 && (
          <div className="flex flex-shrink-0 flex-col gap-0.5 border-t border-border-light px-2 py-2">
            {bottomLinks.map((link) => (
              <NavMenuItem
                key={link.id}
                link={link}
                isActive={link.id === active}
                setActive={setActive}
                compact={true}
              />
            ))}
          </div>
        )}

        {/* Account Settings */}
        <div className="flex-shrink-0 border-t border-border-light px-2 py-2">
          <Suspense fallback={<Skeleton className="h-10 w-full rounded-lg" />}>
            <AccountSettings />
          </Suspense>
        </div>
      </div>

      {/* Resize handle */}
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize sidebar"
        tabIndex={expanded ? 0 : -1}
        className={cn(
          'absolute right-0 top-0 z-10 h-full w-1 cursor-col-resize transition-colors hover:bg-border-medium active:bg-border-heavy',
          expanded ? 'opacity-100' : 'pointer-events-none opacity-0',
        )}
        style={{ transition: expanded ? 'opacity 200ms ease 80ms' : 'opacity 150ms ease' }}
        onMouseDown={onResizeStart}
        onKeyDown={(e) => {
          if (e.key === 'ArrowLeft') {
            onResizeKeyboard('shrink');
          } else if (e.key === 'ArrowRight') {
            onResizeKeyboard('grow');
          }
        }}
      />
    </>
  );
}

export default memo(Sidebar);
