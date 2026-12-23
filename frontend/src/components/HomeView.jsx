import { ArrowRight, CheckCircle2, HardDrive, RotateCcw, Shield, Sparkles } from 'lucide-react';

const MODES = [
  {
    id: 'cleanup',
    Icon: Sparkles,
    tag: 'Sem formatar',
    color: 'var(--accent-emerald)',
    glow: 'var(--accent-emerald-glow)',
    title: 'Só limpar o PC',
    text: 'Libere espaço com segurança e descubra o que deixa o Windows lento, sem apagar seus dados.',
    highlights: ['Caches seguros e Lixeira', 'Diagnóstico de inicialização e logs'],
  },
  {
    id: 'format',
    Icon: HardDrive,
    tag: 'Antes de formatar',
    color: 'var(--accent-blue)',
    glow: 'var(--accent-blue-glow)',
    title: 'Preparar formatação',
    text: 'Mapeie pastas importantes, programas do winget, Wi-Fi, chave do Windows e saúde física do disco.',
    highlights: ['Backup em um clique, com pausa e retomada', 'Cofre criptografado Segredos.enc'],
  },
  {
    id: 'recovery',
    Icon: RotateCcw,
    tag: 'Pós-formatação',
    color: 'var(--accent-amber)',
    glow: 'var(--accent-amber-glow)',
    title: 'Restaurar após formatar',
    text: 'Abra o plano salvo no pen drive ou HD externo para reconectar redes e devolver tudo ao lugar.',
    highlights: ['Restauração em um clique (.bat)', 'Tutoriais offline e chave salva'],
  },
];

export function HomeView({ onSelect }) {
  return (
    <div className="container">
      <header className="header hero-header">
        <div className="hero-eyebrow">
          <Shield size={16} aria-hidden="true" /> Assistente local de manutenção e formatação para Windows
        </div>
        <h1>O que você quer fazer neste PC?</h1>
        <p>Tudo roda localmente no seu computador. Nada é enviado pela internet e nenhuma ação destrutiva ocorre sem confirmação.</p>
      </header>

      <main className="home-grid">
        {MODES.map(({ id, Icon, tag, color, glow, title, text, highlights }) => (
          <button
            key={id}
            type="button"
            className="mode-card"
            style={{ '--mode-color': color, '--mode-glow': glow }}
            onClick={() => onSelect(id)}
          >
            <div className="mode-card-top">
              <span className="mode-icon-box" aria-hidden="true">
                <Icon size={28} className="mode-icon" />
              </span>
              <span className="mode-tag">{tag}</span>
            </div>
            <span className="mode-title">{title}</span>
            <span className="mode-text">{text}</span>
            <ul className="mode-highlights" aria-hidden="true">
              {highlights.map((item) => (
                <li key={item}>
                  <CheckCircle2 size={15} /> {item}
                </li>
              ))}
            </ul>
            <span className="mode-go">
              Abrir modo <ArrowRight size={18} aria-hidden="true" />
            </span>
          </button>
        ))}
      </main>
    </div>
  );
}
