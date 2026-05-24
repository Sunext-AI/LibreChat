import { useLocalize } from '~/hooks';
import { CustomMenu as Menu, CustomMenuItem as MenuItem } from './CustomMenu';
import { useModelSelectorContext } from './ModelSelectorContext';
import { useModelSelectorChatContext } from './ModelSelectorChatContext';

export default function TierDropdown() {
  const localize = useLocalize();
  const { tierSpecs, handleSelectSpec } = useModelSelectorContext();
  const { spec: currentSpec } = useModelSelectorChatContext();

  if (tierSpecs.length === 0) {
    return null;
  }

  const selectedSpec = tierSpecs.find((s) => s.name === currentSpec) ?? tierSpecs[0];

  const trigger = (
    <button
      className="my-0.5 flex h-8 items-center justify-center gap-1.5 rounded-lg bg-transparent px-2 py-1 text-xs text-text-primary transition-colors hover:bg-surface-hover"
      aria-label={localize('com_ui_select_model')}
    >
      <span className="max-w-[120px] truncate">{selectedSpec.label}</span>
    </button>
  );

  return (
    <Menu trigger={trigger}>
      {tierSpecs.map((spec) => (
        <MenuItem
          key={spec.name}
          onClick={() => handleSelectSpec(spec)}
          className={spec.name === currentSpec ? 'font-medium text-text-primary' : ''}
        >
          {spec.label}
        </MenuItem>
      ))}
    </Menu>
  );
}
