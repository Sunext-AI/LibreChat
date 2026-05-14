import type { NavLink } from '~/common';
import { useActivePanel } from '~/Providers';
import ConversationsSection from '~/components/UnifiedSidebar/ConversationsSection';

/**
 * Renders the active sidebar panel content.
 * When the active panel matches a link, that link's Component is shown.
 * Otherwise, ConversationsSection is shown as the default content
 * (chat history with marketplace at the top).
 */
export default function Nav({ links }: { links: NavLink[] }) {
  const { active } = useActivePanel();
  const matchedLink = links.find((link) => link.id === active);

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto overflow-x-hidden text-text-primary">
      {matchedLink && matchedLink.Component ? (
        <matchedLink.Component key={matchedLink.id} />
      ) : (
        <ConversationsSection />
      )}
    </div>
  );
}
