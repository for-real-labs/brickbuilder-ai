import React, { useId, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';

interface ColorOption { value: string; name: string; hex?: string }

export function ColorSwatch({ hex }: { hex?: string }) {
  return hex ? <span className="parts-color-swatch" style={{ backgroundColor: hex }} aria-hidden="true" /> : null;
}

export function ColorSwatchDropdown({ label, value, options, onChange }: {
  label: string; value: string; options: ColorOption[]; onChange: (value: string) => void;
}) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const selected = options.find(option => option.value === value);
  const visible = options.filter(option => option.name.toLowerCase().includes(query.trim().toLowerCase()));
  function close() {
    setOpen(false);
    setQuery('');
  }

  return <div className="parts-color-dropdown" onBlur={event => {
    if (!event.currentTarget.contains(event.relatedTarget)) close();
  }} onKeyDown={event => {
    if (event.key === 'Escape' && open) {
      event.stopPropagation();
      close();
      trigger.current?.focus();
    }
  }}>
    <span id={`${id}-label`}>{label}</span>
    <button ref={trigger} type="button" className="parts-color-trigger" aria-expanded={open}
      aria-controls={open ? id : undefined} aria-labelledby={`${id}-label ${id}-value`}
      onClick={() => { if (open) close(); else setOpen(true); }}>
      <ColorSwatch hex={selected?.hex} /><span id={`${id}-value`}>{selected?.name ?? 'Choose color'}</span>
      <ChevronDown size={16} aria-hidden="true" />
    </button>
    {open && <div id={id} className="parts-color-options" role="group" aria-labelledby={`${id}-label`}>
      {options.length > 20 && <input aria-label="Find a color" value={query} onChange={event => setQuery(event.target.value)} />}
      {visible.map(option => <button key={option.value} type="button" aria-pressed={option.value === value} onClick={() => {
        onChange(option.value);
        close();
        trigger.current?.focus();
      }}><ColorSwatch hex={option.hex} />{option.name}</button>)}
      {!visible.length && <p>No matching colors.</p>}
    </div>}
  </div>;
}
