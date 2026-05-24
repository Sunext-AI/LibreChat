import { useMemo } from 'react';
import { EModelEndpoint } from 'librechat-data-provider';
import type { Endpoint } from '~/common';
import { useAgentDefaultPermissionLevel } from '~/hooks/Agents';
import { useListAgentsQuery } from '~/data-provider';
import { useLocalize } from '~/hooks';
import { CustomMenu as Menu, CustomMenuItem as MenuItem } from './CustomMenu';
import { useModelSelectorContext } from './ModelSelectorContext';
import { useModelSelectorChatContext } from './ModelSelectorChatContext';

export default function AgentSelector() {
  const localize = useLocalize();
  const permissionLevel = useAgentDefaultPermissionLevel();
  const { endpointsConfig, tierSpecs, handleSelectModel, handleSelectSpec } =
    useModelSelectorContext();
  const { agent_id } = useModelSelectorChatContext();

  const { data: agents = [] } = useListAgentsQuery(
    { requiredPermission: permissionLevel },
    { select: (data) => data?.data ?? [] },
  );

  const agentsEndpoint = useMemo<Endpoint>(
    () => ({ value: EModelEndpoint.agents, label: 'Agents', hasModels: true, icon: null }),
    [],
  );

  if (!endpointsConfig?.[EModelEndpoint.agents] || agents.length === 0) {
    return null;
  }

  const selectedAgent = agents.find((a) => a.id === agent_id);

  const trigger = (
    <button
      className="my-0.5 flex h-8 items-center justify-center gap-1.5 rounded-lg bg-transparent px-2 py-1 text-xs text-text-primary transition-colors hover:bg-surface-hover"
      aria-label={localize('com_ui_select_agent')}
    >
      <span className="max-w-[120px] truncate">
        {selectedAgent?.name ?? localize('com_ui_select_agent')}
      </span>
    </button>
  );

  return (
    <Menu trigger={trigger}>
      <MenuItem
        onClick={() => {
          const fallback = tierSpecs[0];
          if (fallback) {
            handleSelectSpec(fallback);
          }
        }}
        className="text-text-secondary"
      >
        — {localize('com_ui_select_agent')} —
      </MenuItem>
      {agents.map((agent) => (
        <MenuItem
          key={agent.id}
          onClick={() => handleSelectModel(agentsEndpoint, agent.id)}
          className={agent.id === agent_id ? 'font-medium text-text-primary' : ''}
        >
          {agent.name}
        </MenuItem>
      ))}
    </Menu>
  );
}
