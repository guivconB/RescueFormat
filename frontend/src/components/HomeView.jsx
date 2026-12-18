import { ArrowRight, HardDrive, RotateCcw, Shield, Sparkles } from 'lucide-react';

const MODES = [
  {
    id: 'cleanup',
    Icon: Sparkles,
    color: 'var(--accent-emerald)',
    title: 'Só limpar o PC',
    text: 'Libere espaço e veja o que deixa o Windows lento, sem formatar nada.',
  },
  {
    id: 'format',
    Icon: HardDrive,
    color: 'var(--accent-blue)',
    title: 'Preparar formatação',
    text: 'Mapeie pastas, programas, Wi-Fi e licença, e gere o backup antes de formatar.',
  },
  {
    id: 'recovery',
    Icon: RotateCcw,
    color: 'var(--accent-amber)',
    title: 'Restaurar após formatar',
    text: 'Abra o plano salvo no pen drive e devolva tudo ao lugar no Windows novo.',
  },
];

export function HomeView({ onSelect }) {
  return (
    <div className="container">
      <header className="header">
        <h1>RescueFormat <Shield size={56} style={{ color: 'var(--accent-blue)' }} aria-hidden="true" /></h1>
        <p>O que você quer fazer com este computador?</p>
      </header>

      <main className="home-grid">
        {MODES.map(({ id, Icon, color, title, text }) => (
          <button key={id} type="button" className="mode-card" style={{ '--mode-color': color }} onClick={() => onSelect(id)}>
            <Icon size={40} aria-hidden="true" className="mode-icon" />
            <span className="mode-title">{title}</span>
            <span className="mode-text">{text}</span>
            <span className="mode-go">Começar <ArrowRight size={18} aria-hidden="true" /></span>
          </button>
        ))}
      </main>
    </div>
  );
}
