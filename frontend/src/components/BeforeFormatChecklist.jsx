import { ClipboardCheck, Database, GitBranch, HardDrive, KeyRound, ShieldCheck, Smartphone } from 'lucide-react';
import '../bookmarks.css';
import { exportTitle } from '../lib/format';

// Mesmos textos de BEFORE_FORMAT_CHECKLIST em backend/offline_guide.py
const ITEMS = [
  {
    Icon: KeyRound,
    title: 'Senhas do navegador',
    text: 'Não entram no backup, porque são criptografadas para este Windows. Confirme que a sincronização da conta está ligada ou guarde as senhas em um gerenciador.',
  },
  {
    Icon: Smartphone,
    title: 'Autenticador em duas etapas',
    text: 'Garanta acesso aos códigos por outro aparelho ou tenha os códigos de recuperação à mão.',
  },
  {
    Icon: ShieldCheck,
    title: 'Conta Microsoft e BitLocker',
    text: 'Tenha a senha da conta e a chave de recuperação do BitLocker anotadas fora deste PC.',
  },
];

export function BeforeFormatChecklist({ repos = [], databases = [], partitions = [] }) {
  const names = (list) => list.map((i) => i.name).join(', ');
  const items = [
    ...(repos.length > 0 ? [{
      Icon: GitBranch,
      title: 'Projetos com trabalho só neste PC',
      text: `Há alterações, commits ou stash fora do servidor em: ${names(repos)}. Faça commit e push antes de formatar.`,
    }] : []),
    ...(databases.length > 0 ? [{
      Icon: Database,
      title: exportTitle(databases),
      text: `O backup não copia: ${names(databases)}. Exporte os que você usa e guarde os arquivos no backup.`,
    }] : []),
    ...(partitions.length > 0 ? [{
      Icon: HardDrive,
      title: 'Outras partições do mesmo disco',
      text: `No mesmo disco físico do Windows: ${names(partitions)}. Na instalação, não apague essas partições, ou copie os arquivos delas para outro disco antes.`,
    }] : []),
    ...ITEMS,
  ];

  return (
    <section className="asset-box before-format" aria-labelledby="before-format-title">
      <h3 id="before-format-title">
        <ClipboardCheck size={20} className="icon-inline" aria-hidden="true" />
        Antes de formatar, confira
      </h3>
      <p>O backup não cobre estes itens. Confira enquanto este Windows ainda abre.</p>
      <ul className="before-format-list">
        {items.map(({ Icon, title, text }) => (
          <li key={title}>
            <Icon size={18} aria-hidden="true" />
            <div>
              <strong>{title}</strong>
              <p>{text}</p>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
