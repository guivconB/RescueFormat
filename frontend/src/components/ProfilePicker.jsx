import { Code2, Gamepad2, GraduationCap, KeyRound, Undo2 } from 'lucide-react';
import '../profiles.css';
import { changeSummary, PROFILES } from '../lib/profiles';
import { shortList } from '../lib/selection';

const ICONS = { dev: Code2, gamer: Gamepad2, student: GraduationCap };

function ChangeNote({ change, onUndo }) {
  const { added, removed, hasConfig } = changeSummary(change);
  const isSame = added.length === 0 && removed.length === 0;
  return (
    <div className="profile-note" role="status">
      <p>
        {isSame && 'Nada mudou: tudo o que este perfil pede já estava marcado.'}
        {added.length > 0 && <>Entrou: <strong>{shortList(added, 6)}</strong>. </>}
        {removed.length > 0 && <>Saiu, porque dá para baixar de novo: <strong>{shortList(removed, 6)}</strong>.</>}
      </p>
      {hasConfig && (
        <p className="credential-note">
          <KeyRound size={14} aria-hidden="true" />
          Pastas de configuração podem ter logins e chaves, que vão sem criptografia para o destino.
        </p>
      )}
      {!isSame && (
        <button type="button" className="link-btn" onClick={onUndo}>
          <Undo2 size={14} aria-hidden="true" /> Desfazer
        </button>
      )}
    </div>
  );
}

// Atalhos para ajustar a seleção. O perfil não é um modo: depois dele dá para marcar e desmarcar à vontade.
export function ProfilePicker({ change, onApply, onUndo }) {
  return (
    <section className="profile-picker" aria-labelledby="profile-title">
      <div className="profile-head">
        <h2 id="profile-title">Ajuste rápido da seleção</h2>
        <p>Um perfil nunca desmarca suas pastas pessoais. Depois dele, você ainda pode mudar qualquer item.</p>
      </div>
      <div className="profile-options">
        {PROFILES.map((profile) => {
          const Icon = ICONS[profile.id];
          const active = Boolean(change) && change.id === profile.id;
          return (
            <button key={profile.id} type="button" className="profile-option" aria-pressed={active} onClick={() => (active ? onUndo() : onApply(profile))}>
              <Icon size={24} aria-hidden="true" />
              <span>
                <strong>{profile.name}</strong>
                {profile.text}
              </span>
            </button>
          );
        })}
      </div>
      {change && <ChangeNote change={change} onUndo={onUndo} />}
    </section>
  );
}
