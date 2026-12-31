'use client';

import { useEffect, useRef, useState } from 'react';
import { managerSummary, managerExplain, managerAsk, wakeApi } from '../lib/api';

const QUICK = [
  'Aaj kya karna zaroori hai?',
  'Kaun si sizes low ya out of stock hain?',
  'Pichle 30 din ki sales kaisi rahi?',
  'Profit kitna hai?',
  'Kaun se products slow hain?',
];
const EXPLAIN = [['profit', 'Profit'], ['return_rate', 'Return rate'], ['slow_moving', 'Slow moving'], ['stock_value', 'Stock value'], ['late_payment', 'Late payment']];

export default function Manager({ onBack }) {
  const [sum, setSum] = useState(null);
  const [chat, setChat] = useState([]);
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [rule, setRule] = useState(null);
  const end = useRef(null);

  useEffect(() => {
    wakeApi();
    setBusy('Loading your summary…');
    managerSummary().then(setSum).catch((e) => setError(e.message)).finally(() => setBusy(''));
  }, []);
  useEffect(() => { if (end.current) end.current.scrollIntoView({ behavior: 'smooth' }); }, [chat, busy]);

  async function send(text) {
    const t = (text || q).trim();
    if (!t || busy) return;
    setError(''); setQ('');
    const history = chat.filter((m) => m.text).map((m) => ({ role: m.role, text: m.text }));
    setChat((c) => [...c, { role: 'user', text: t }]);
    setBusy('Thinking…');
    try {
      const r = await managerAsk(t, history);
      setChat((c) => [...c, { role: 'assistant', text: r.answer, res: r }]);
    } catch (e) { setError(e.message); }
    setBusy('');
  }
  async function explain(topic) {
    setError('');
    try { setRule(await managerExplain(topic)); } catch (e) { setError(e.message); }
  }

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ marginTop: 12 }}>AI Manager</h2>
      <div className='warnbox'>
        Answers use only the data stored in this app. If something is missing it will say so. The summary below uses fixed rules, no AI.
        AI answers are checked: a number that is not in your data is blocked.
      </div>
      {error && <div className='error'>{error}</div>}

      {sum && (
        <div className='card'>
          <h3>Today ({sum.as_of})</h3>
          {sum.lines.map((l, i) => <p key={i} style={{ margin: '4px 0' }}>{l}</p>)}
          {sum.alerts.length > 0 && <h4 style={{ marginTop: 10 }}>Alerts</h4>}
          {sum.alerts.map((a, i) => <div className={a.level === 'error' ? 'error' : 'warnbox'} key={i}>{a.text}</div>)}
          {sum.recommendations.length > 0 && <h4 style={{ marginTop: 10 }}>Suggestions</h4>}
          {sum.recommendations.map((r, i) => (
            <div className='muted' key={i} style={{ margin: '4px 0' }}>• {r.text} <i>(because: {r.because})</i></div>
          ))}
          {sum.missing.length > 0 && <h4 style={{ marginTop: 10 }}>Information missing</h4>}
          {sum.missing.map((m, i) => <div className='emptybox' key={i}>{m}</div>)}
          <p className='muted'>{sum.note}</p>
        </div>
      )}

      <div className='card'>
        <h3>How is it calculated?</h3>
        <div className='chips'>
          {EXPLAIN.map(([k, l]) => <button key={k} className={'chip' + (rule && rule.topic === k ? ' active' : '')} onClick={() => explain(k)}>{l}</button>)}
        </div>
        {rule && <p className='muted'>{rule.text}</p>}
      </div>

      <div className='card'>
        <h3>Ask</h3>
        <div className='chips'>
          {QUICK.map((t) => <button key={t} className='chip' disabled={!!busy} onClick={() => send(t)}>{t}</button>)}
        </div>
        {chat.map((m, i) => (
          <div key={i} style={{ margin: '10px 0', textAlign: m.role === 'user' ? 'right' : 'left' }}>
            <div style={{ display: 'inline-block', maxWidth: '92%', padding: '8px 12px', borderRadius: 12, textAlign: 'left', whiteSpace: 'pre-wrap',
              background: m.role === 'user' ? '#ede9fe' : '#f3f4f6' }}>
              {m.role === 'user' ? m.text : m.text || (
                <>
                  <b>No AI answer was shown.</b> {m.res.ai_error}
                  {m.res.summary && m.res.summary.lines.map((l, j) => <div key={j}>{l}</div>)}
                </>
              )}
            </div>
            {m.role === 'assistant' && m.res && m.res.checked && <div className='muted' style={{ fontSize: 11 }}>{m.res.note}</div>}
            {m.role === 'assistant' && m.res && m.res.unavailable && m.res.unavailable.length > 0 && (
              <div className='muted' style={{ fontSize: 11 }}>Could not read: {m.res.unavailable.map((u) => u.section).join(', ')}</div>
            )}
          </div>
        ))}
        {busy && <p className='muted'>{busy}</p>}
        <div ref={end} />
        <div className='row'>
          <input placeholder='Apna sawaal likho…' value={q} maxLength={500} onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') send(); }} />
          <button className='btn small' disabled={!!busy || !q.trim()} onClick={() => send()}>Send</button>
        </div>
      </div>
    </div>
  );
}
