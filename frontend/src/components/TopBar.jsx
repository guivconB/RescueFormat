import { HardDrive, Home, RotateCcw, Shield, Sparkles } from 'lucide-react';

const NAV_ITEMS = [
  { id: 'home', label: 'Início', Icon: Home, accent: 'var(--text-primary)' },
  { id: 'cleanup', label: 'Só limpar o PC', Icon: Sparkles, accent: 'var(--accent-emerald)' },
  { id: 'format', label: 'Preparar formatação', Icon: HardDrive, accent: 'var(--accent-blue)' },
  { id: 'recovery', label: 'Restaurar', Icon: RotateCcw, accent: 'var(--accent-amber)' },
];

export function TopBar({ mode, onSelect, hasScanData, hasCleanupData, children }) {
  return (
    <header className="topbar-wrap">
      <nav className="topbar" aria-label="Navegação principal">
        <button type="button" className="topbar-brand" onClick={() => onSelect('home')}>
          <span className="topbar-logo" aria-hidden="true">
            <Shield size={20} />
          </span>
          <span className="topbar-title">RescueFormat</span>
          <span className="topbar-tag">Local</span>
        </button>

        <div className="topbar-nav" role="list">
          {NAV_ITEMS.map(({ id, label, Icon, accent }) => {
            const active = mode === id;
            const showDot = ((id === 'format' && hasScanData) || (id === 'cleanup' && hasCleanupData)) && !active;
            return (
              <button
                key={id}
                type="button"
                role="listitem"
                className={`topbar-pill ${active ? 'active' : ''}`}
                style={{ '--pill-accent': accent }}
                aria-current={active ? 'page' : undefined}
                onClick={() => onSelect(id)}
              >
                <Icon size={16} aria-hidden="true" />
                <span>{label}</span>
                {showDot && <span className="topbar-dot" title="Análise carregada nesta sessão" aria-hidden="true" />}
              </button>
            );
          })}
        </div>
      </nav>
      {children}
    </header>
  );
}
