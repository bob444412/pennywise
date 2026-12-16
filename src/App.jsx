import { useMemo, useRef, useState } from 'react';

const initial = [
  { date: '2026-12-08', merchant: 'WHOLE FOODS MARKET', amount: 68.42, category: 'Groceries' },
  { date: '2026-12-07', merchant: 'NETFLIX.COM', amount: 15.49, category: 'Subscriptions' },
  { date: '2026-12-06', merchant: 'SWEETGREEN', amount: 17.86, category: 'Restaurants' },
  { date: '2026-12-05', merchant: 'UBER TRIP', amount: 21.30, category: 'Transport' },
  { date: '2026-12-04', merchant: 'SPOTIFY USA', amount: 11.99, category: 'Subscriptions' },
  { date: '2026-12-03', merchant: 'TARGET', amount: 43.18, category: 'Shopping' },
  { date: '2026-12-02', merchant: 'TRADER JOE S', amount: 52.67, category: 'Groceries' },
  { date: '2026-11-28', merchant: 'HULU', amount: 9.99, category: 'Subscriptions' },
  { date: '2026-11-25', merchant: 'WHOLE FOODS MARKET', amount: 74.08, category: 'Groceries' },
  { date: '2026-11-20', merchant: 'UBER TRIP', amount: 16.50, category: 'Transport' },
  { date: '2026-11-07', merchant: 'NETFLIX.COM', amount: 15.49, category: 'Subscriptions' },
  { date: '2026-11-04', merchant: 'SPOTIFY USA', amount: 11.99, category: 'Subscriptions' },
  { date: '2026-10-28', merchant: 'HULU', amount: 9.99, category: 'Subscriptions' },
  { date: '2026-10-07', merchant: 'NETFLIX.COM', amount: 15.49, category: 'Subscriptions' },
  { date: '2026-10-04', merchant: 'SPOTIFY USA', amount: 11.99, category: 'Subscriptions' },
];

const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '');
const icons = { Overview: '◫', Subscriptions: '↻', Transactions: '⇄', Insights: '✧' };
const money = (n) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(n || 0);
const niceDate = (date) => new Date(`${date}T12:00:00`).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });

function Icon({ name, size = 18 }) {
  const common = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true };
  const paths = {
    upload: <><path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M20 16.5v3a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 19.5v-3"/></>,
    arrow: <><path d="M7 17 17 7"/><path d="M7 7h10v10"/></>,
    spark: <><path d="m12 3 1.9 5.8L20 11l-6.1 2.2L12 19l-2-5.8L4 11l6-2.2L12 3Z"/><path d="m19 15 .9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15Z"/></>,
    search: <><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/></>,
    bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10 21h4"/></>,
    chevron: <path d="m9 18 6-6-6-6"/>,
    check: <path d="m5 12 4 4L19 6"/>,
    card: <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18"/></>,
  };
  return <svg {...common}>{paths[name]}</svg>;
}

function App() {
  const [transactions, setTransactions] = useState(initial);
  const [active, setActive] = useState('Overview');
  const [notice, setNotice] = useState('');
  const [insightNote, setInsightNote] = useState('');
  const [insightSource, setInsightSource] = useState('local');
  const [aiBusy, setAiBusy] = useState(false);
  const [aiError, setAiError] = useState('');
  const [busy, setBusy] = useState(false);
  const [period, setPeriod] = useState('This month');
  const inputRef = useRef(null);
  const currentMonth = transactions.reduce((m, t) => (t.date > m ? t.date.slice(0, 7) : m), '') || new Date().toISOString().slice(0, 7);
  const currentMonthLabel = new Date(`${currentMonth}-01T12:00:00`).toLocaleDateString('en-US', { month: 'long', year: 'numeric' });

  const subscriptions = useMemo(() => {
    const groups = {};
    for (const tx of transactions) {
      const name = tx.merchant.trim().toUpperCase();
      (groups[name] ||= []).push(tx);
    }
    return Object.entries(groups).flatMap(([merchant, txs]) => {
      const chronological = [...txs].sort((a, b) => new Date(a.date) - new Date(b.date));
      const monthlyGaps = chronological.slice(1).filter((tx, index) => {
        const days = (new Date(`${tx.date}T12:00:00`) - new Date(`${chronological[index].date}T12:00:00`)) / 86_400_000;
        return days >= 25 && days <= 35;
      });
      // For this MVP, a repeated merchant is a subscription candidate only when charges recur about monthly.
      if (!monthlyGaps.length) return [];
      const recent = chronological.slice(-3);
      return [{
        merchant: titleCase(merchant),
        amount: recent.reduce((sum, tx) => sum + Number(tx.amount), 0) / recent.length,
        category: 'Monthly',
        last: chronological.at(-1).date,
        count: txs.length,
      }];
    }).sort((a, b) => b.amount - a.amount);
  }, [transactions]);
  const monthlySpending = useMemo(() => transactions.filter(t => t.date?.startsWith(currentMonth)).reduce((s, t) => s + Number(t.amount), 0), [transactions, currentMonth]);
  const subscriptionTotal = subscriptions.reduce((s, x) => s + x.amount, 0);
  const categories = useMemo(() => {
    const sums = {};
    transactions.filter(t => t.date?.startsWith(currentMonth)).forEach(t => { sums[t.category || 'Other'] = (sums[t.category || 'Other'] || 0) + Number(t.amount); });
    const colors = { Groceries: '#b2d9b5', Restaurants: '#f0bc8c', Subscriptions: '#a9b8e7', Transport: '#e7a3aa', Shopping: '#dfc37b', Other: '#b7bec8' };
    return Object.entries(sums).map(([name, value]) => ({ name, value, color: colors[name] || colors.Other })).sort((a, b) => b.value - a.value);
  }, [transactions, currentMonth]);
  const totalCategory = categories.reduce((s, c) => s + c.value, 0) || 1;
  const bars = useMemo(() => {
    const [y, m] = currentMonth.split('-').map(Number);
    const months = Array.from({ length: 6 }, (_, i) => {
      const d = new Date(y, m - 6 + i, 1);
      const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
      return { key, month: d.toLocaleDateString('en-US', { month: 'short' }),
               total: transactions.filter(t => t.date?.startsWith(key)).reduce((sum, t) => sum + Number(t.amount), 0) };
    });
    const max = Math.max(...months.map(x => x.total), 1);
    return months.map(x => ({ ...x, value: Math.round(x.total / max * 89) }));
  }, [transactions, currentMonth]);
  const prevMonthSpending = bars.at(-2)?.total || 0;
  const monthChange = prevMonthSpending ? ((monthlySpending - prevMonthSpending) / prevMonthSpending * 100) : null;

  async function uploadFile(file) {
    if (!file) return;
    setBusy(true); setNotice(''); setInsightNote(''); setInsightSource('local'); setAiError('');
    try {
      const form = new FormData(); form.append('file', file);
      const response = await fetch(`${API_BASE}/api/analyze`, { method: 'POST', body: form });
      if (!response.ok) {
        const detail = await response.json().then(d => d.detail).catch(() => null);
        throw new Error(detail || `Upload failed (${response.status}).`);
      }
      const data = await response.json(); setTransactions(data.transactions);
      setNotice(`Analyzed ${data.transactions.length} transactions from ${file.name}.`);
    } catch (err) {
      setNotice(/failed to fetch|networkerror|load failed/i.test(err.message) ? 'Could not reach the Pennywise API. Check that the backend is running (see README.md).' : err.message);
    } finally { setBusy(false); if (inputRef.current) inputRef.current.value = ''; }
  }

  function getInsight() {
    const thisMonth = transactions.filter(tx => tx.date?.startsWith(currentMonth));
    if (!thisMonth.length) {
      setInsightNote(`There are no transactions dated ${currentMonthLabel} in this file yet. Upload a recent statement to see a monthly summary.`);
      return;
    }
    const totals = thisMonth.reduce((acc, tx) => {
      const category = tx.category || 'Other';
      acc[category] = (acc[category] || 0) + Number(tx.amount);
      return acc;
    }, {});
    const [topCategory, topAmount] = Object.entries(totals).sort((a, b) => b[1] - a[1])[0];
    const monthlySubscriptions = subscriptions.reduce((sum, sub) => sum + sub.amount, 0);
    const subscriptionNote = subscriptions.length
      ? ` The file also has ${subscriptions.length} likely monthly subscriptions, estimated at ${money(monthlySubscriptions)} per month; review them to see whether they’re all still useful.`
      : ' No monthly recurring charges were detected in this file.';
    setInsightSource('local'); setAiError(''); setInsightNote(`Your largest spending category in ${currentMonthLabel} is ${topCategory} at ${money(topAmount)}.${subscriptionNote}`);
  }


  async function getAiInsight() {
    // Privacy: only aggregated totals leave the browser — never merchants/dates.
    const thisMonth = transactions.filter(tx => tx.date?.startsWith(currentMonth));
    const categoryTotals = {};
    thisMonth.forEach(tx => { const c = tx.category || 'Other'; categoryTotals[c] = Math.round(((categoryTotals[c] || 0) + Number(tx.amount)) * 100) / 100; });
    const payload = {
      month: currentMonth,
      total_spending: Math.round(thisMonth.reduce((sum, tx) => sum + Number(tx.amount), 0) * 100) / 100,
      transaction_count: thisMonth.length,
      category_totals: categoryTotals,
      subscription_count: subscriptions.length,
      subscription_monthly_total: Math.round(subscriptionTotal * 100) / 100,
    };
    setAiBusy(true); setAiError('');
    try {
      const response = await fetch(`${API_BASE}/api/insights/llm`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });
      if (!response.ok) throw new Error(`AI insight failed (${response.status}).`);
      const data = await response.json();
      setInsightNote(data.action ? `${data.insight} ${data.action}` : data.insight);
      setInsightSource(data.source === 'llm' ? 'ai' : 'local');
      if (data.source !== 'llm') setAiError('AI is not configured on the server, so this is the local rule-based note.');
    } catch (err) {
      setAiError(/failed to fetch|networkerror|load failed/i.test(err.message)
        ? 'Could not reach the Pennywise API for an AI insight. The local note still works.'
        : err.message);
    } finally { setAiBusy(false); }
  }

  function resetDemo() { setTransactions(initial); setNotice('Demo transactions restored.'); setInsightNote(''); setInsightSource('local'); setAiError(''); setActive('Overview'); }
  const shownTransactions = [...transactions].sort((a, b) => b.date.localeCompare(a.date));
  const shownSubscriptions = subscriptions;

  return <div className="app-shell">
    <aside className="sidebar">
      <a className="brand" href="#overview" onClick={() => setActive('Overview')}><span className="brand-mark">p</span><span>pennywise<span className="brand-dot">.</span></span></a>
      <div className="workspace-label">YOUR WORKSPACE</div>
      <nav className="nav-list" aria-label="Main navigation">
        {['Overview', 'Subscriptions', 'Transactions', 'Insights'].map(item => <button key={item} className={`nav-item ${active === item ? 'active' : ''}`} onClick={() => setActive(item)}><span className="nav-icon">{icons[item]}</span>{item}{item === 'Subscriptions' && <span className="nav-count">{subscriptions.length}</span>}</button>)}
      </nav>
      <div className="sidebar-spacer" />
      <div className="privacy-card"><span className="privacy-icon">⌑</span><div><strong>You control your data</strong><p>CSV uploads stay in this app. Local insights never leave your browser; the optional AI insight sends only category totals — never merchants or dates.</p></div></div>
      <button className="profile-button"><span className="avatar">V</span><span className="profile-copy"><strong>Veeksha</strong><small>Personal account</small></span><span className="dots">···</span></button>
    </aside>

    <main className="main-area">
      <header className="topbar"><div className="breadcrumb">Workspace <span>/</span> <b>{active}</b></div><div className="top-actions"><button className="icon-button" aria-label="Search"><Icon name="search" /></button><button className="icon-button bell" aria-label="Notifications"><Icon name="bell" /><i /></button><span className="top-avatar">V</span></div></header>
      <div className="content-wrap">
        <div className="page-heading"><div><div className="eyebrow">{new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }).toUpperCase()}</div><h1>{active === 'Overview' ? 'Good afternoon, Veeksha' : active}</h1><p className="page-subtitle">{active === 'Overview' ? 'Here’s a clear look at where your money is going.' : pageSubtitle(active)}</p></div><div className="heading-actions"><button className="button button-light" onClick={resetDemo}>Reset demo</button><button className="button button-primary" onClick={() => inputRef.current?.click()}><Icon name="upload" size={16} />{busy ? 'Working…' : 'Upload transactions'}</button><input ref={inputRef} type="file" accept=".csv,text/csv" hidden onChange={e => uploadFile(e.target.files?.[0])} /></div></div>
        {notice && <div className="notice" role="status">{notice}<button onClick={() => setNotice('')} aria-label="Dismiss">×</button></div>}

        {active === 'Overview' && <>
          <section className="metrics-grid">
            <Metric title="Total spending" value={money(monthlySpending)} change={monthChange === null ? currentMonthLabel : `${monthChange >= 0 ? '+' : ''}${monthChange.toFixed(1)}%`} trend={monthChange > 0 ? 'up' : 'neutral'} note="vs. last month" icon="card" />
            <Metric title="Subscriptions" value={money(subscriptionTotal)} change={`${subscriptions.length} found`} trend="neutral" note="recurring services" icon="repeat" />
            <Metric title="Charges to review" value={money(subscriptionTotal)} change={`${subscriptions.length} services`} trend="neutral" note="likely monthly charges" icon="spark" />
            <Metric title="Transactions" value={String(transactions.length)} change="All time" trend="neutral" note="in your file" icon="arrows" />
          </section>
          <section className="dashboard-grid">
            <div className="panel spending-panel"><div className="panel-header"><div><h2>Spending overview</h2><p>Your monthly spending at a glance</p></div><select value={period} onChange={e => setPeriod(e.target.value)} aria-label="Select period"><option>This month</option><option>Last 6 months</option></select></div><div className="chart-summary"><strong>{money(monthlySpending)}</strong>{monthChange !== null && <><span className="positive"><Icon name="arrow" size={13} /> {monthChange >= 0 ? '+' : ''}{monthChange.toFixed(1)}%</span><span className="muted">vs last month</span></>}</div><div className="bar-chart"><div className="chart-y-labels"><span>$2k</span><span>$1.5k</span><span>$1k</span><span>$500</span><span>$0</span></div><div className="chart-plot"><div className="grid-lines"><i/><i/><i/><i/><i/></div><div className="bars">{bars.map((b, i) => <div className="bar-column" key={b.month}><div className={`bar ${i === bars.length - 1 ? 'bar-current' : ''}`} style={{ height: `${b.value}%` }} title={`${b.month}: ${money(b.total)}`} /><span>{b.month}</span></div>)}</div></div></div></div>
            <div className="panel category-panel"><div className="panel-header"><div><h2>Spending by category</h2><p>This month</p></div><button className="more-button" aria-label="More options">···</button></div><div className="donut-wrap"><div className="donut" style={{ background: donutGradient(categories, totalCategory) }}><div className="donut-center"><small>THIS MONTH</small><strong>{money(monthlySpending)}</strong></div></div></div><div className="category-legend">{categories.slice(0, 4).map(c => <div className="legend-row" key={c.name}><span className="legend-name"><i style={{ background: c.color }} />{c.name}</span><strong>{money(c.value)}</strong><small>{Math.round(c.value / totalCategory * 100)}%</small></div>)}</div></div>
          </section>
          <section className="lower-grid">
            <div className="panel subscriptions-panel"><div className="panel-header"><div><h2>Subscriptions</h2><p>Recurring charges we spotted</p></div><button className="text-link" onClick={() => setActive('Subscriptions')}>View all <Icon name="chevron" size={14} /></button></div><div className="subscription-list">{subscriptions.slice(0, 4).map((sub, i) => <SubscriptionRow key={sub.merchant} sub={sub} i={i} />)}{!subscriptions.length && <EmptyState text="Upload transactions to find recurring charges." />}</div></div>
            <div className="panel insight-card"><div className="insight-top"><span className="sparkle-box"><Icon name="spark" size={18} /></span><span className="ai-label">SMART MONEY NOTE</span><span className="beta">{insightSource === 'ai' ? 'AI' : 'LOCAL'}</span></div><h2>A little more clarity, every month.</h2><p>{insightNote || 'Get a quick summary of your biggest spending category and likely monthly subscriptions. This runs locally from your uploaded transactions.'}</p><button className="button button-insight" onClick={getInsight} disabled={busy}><Icon name="spark" size={15} />{busy ? 'Working…' : 'Generate my insight'}<Icon name="chevron" size={15} /></button><button className="button button-light" onClick={getAiInsight} disabled={aiBusy}><Icon name="spark" size={15} />{aiBusy ? 'Asking AI…' : 'Generate AI insight'}</button>{aiError && <span className="insight-footnote" role="alert">{aiError}</span>}<span className="insight-footnote">{insightSource === 'ai' ? 'AI-generated from category totals only · Review before acting' : 'Calculated locally · AI button sends category totals only'}</span></div>
          </section>
          <section className="panel transactions-panel"><div className="panel-header"><div><h2>Recent transactions</h2><p>Your latest activity</p></div><button className="text-link" onClick={() => setActive('Transactions')}>View all <Icon name="chevron" size={14} /></button></div><TransactionTable transactions={shownTransactions.slice(0, 5)} /></section>
        </>}

        {active === 'Subscriptions' && <section className="panel full-panel"><div className="panel-header"><div><h2>Recurring charges</h2><p>Potential subscriptions identified from repeated merchant charges</p></div><div className="total-pill">{money(subscriptionTotal)} / month</div></div><div className="subscription-list large-list">{shownSubscriptions.map((sub, i) => <SubscriptionRow key={sub.merchant} sub={sub} i={i} />)}{!shownSubscriptions.length && <EmptyState text="No recurring charges detected yet. Upload a CSV with multiple months of transactions." />}</div><div className="fine-print">Subscription detection is an estimate based on repeated merchant names. Check each charge before making changes.</div></section>}
        {active === 'Transactions' && <section className="panel full-panel"><div className="panel-header"><div><h2>All transactions</h2><p>{transactions.length} transactions in this workspace</p></div><button className="button button-light" onClick={() => inputRef.current?.click()}><Icon name="upload" size={15} /> Upload CSV</button></div><TransactionTable transactions={shownTransactions} /></section>}
        {active === 'Insights' && <section className="insight-page"><div className="panel insight-wide"><div className="insight-top"><span className="sparkle-box"><Icon name="spark" size={18} /></span><span className="ai-label">YOUR PERSONAL MONEY NOTE</span><span className="beta">{insightSource === 'ai' ? 'AI' : 'LOCAL'}</span></div><h2>Make sense of your spending.</h2><p>{insightNote || 'Get a short summary of your largest spending category and recurring charges. This calculation runs locally in your app.'}</p><button className="button button-primary" onClick={getInsight} disabled={busy}><Icon name="spark" size={15} />{busy ? 'Working…' : 'Analyze my transactions'}</button><button className="button button-light" onClick={getAiInsight} disabled={aiBusy}><Icon name="spark" size={15} />{aiBusy ? 'Asking AI…' : 'Generate AI insight'}</button>{aiError && <p className="privacy-note" role="alert">{aiError}</p>}<p className="privacy-note">The local summary is calculated in your browser. The optional AI insight sends only aggregated category totals, counts, and subscription estimates to the server — never merchant names, dates, or individual transactions. AI notes are labeled and should be reviewed before acting.</p></div><div className="panel tips-panel"><h2>How insights work</h2><p>Spending totals and recurring charge checks are calculated by the app. The local note combines those calculations directly; the AI note asks a language model to explain the same aggregates, with server-side checks that its numbers match. Review subscription suggestions before acting.</p></div></section>}
        <footer className="footer"><span>Built for more mindful spending</span><span><i /> All numbers are estimates from uploaded transactions</span></footer>
      </div>
    </main>
  </div>;
}

function Metric({ title, value, change, trend, note, icon }) {
  const iconBody = icon === 'card' ? <Icon name="card" size={17} /> : icon === 'spark' ? <Icon name="spark" size={17} /> : icon === 'repeat' ? '↻' : '⇄';
  return <article className="metric-card"><div className="metric-top"><span>{title}</span><span className={`metric-icon ${icon}`}>{iconBody}</span></div><div className="metric-value">{value}</div><div className="metric-foot"><span className={`metric-change ${trend}`}>{trend === 'up' ? '↑ ' : trend === 'good' ? '✦ ' : ''}{change}</span><span>{note}</span></div></article>;
}

function SubscriptionRow({ sub, i }) {
  const colors = ['lavender', 'peach', 'mint', 'blue'];
  const initials = sub.merchant.replace(/[^A-Z0-9 ]/gi, '').split(' ').filter(Boolean).map(w => w[0]).slice(0, 2).join('').toUpperCase();
  return <div className="subscription-row"><span className={`merchant-logo ${colors[i % colors.length]}`}>{initials}</span><span className="sub-name"><strong>{sub.merchant}</strong><small>{sub.category} · Last charged {niceDate(sub.last)}</small></span><span className="sub-frequency">Monthly</span><strong className="sub-amount">{money(sub.amount)}</strong><button className="row-more" aria-label={`More options for ${sub.merchant}`}>···</button></div>;
}

function TransactionTable({ transactions }) {
  return <div className="table-scroll"><table><thead><tr><th>MERCHANT</th><th>CATEGORY</th><th>DATE</th><th className="right">AMOUNT</th></tr></thead><tbody>{transactions.map((tx, i) => <tr key={`${tx.merchant}-${tx.date}-${i}`}><td><span className={`merchant-logo small-logo tint-${i % 4}`}>{tx.merchant?.trim().slice(0, 1).toUpperCase() || '?'}</span><strong>{titleCase(tx.merchant || 'Unknown')}</strong></td><td><span className="category-tag">{tx.category || 'Other'}</span></td><td>{niceDate(tx.date)}</td><td className="right amount">−{money(tx.amount)}</td></tr>)}{!transactions.length && <tr><td colSpan="4" className="empty-cell">No transactions to show.</td></tr>}</tbody></table></div>;
}

function EmptyState({ text }) { return <div className="empty-state"><span>↻</span>{text}</div>; }
function titleCase(value = '') { return value.toLowerCase().replace(/\b\w/g, c => c.toUpperCase()); }
function pageSubtitle(page) { return ({ Subscriptions: 'See recurring charges and estimated monthly costs.', Transactions: 'Review the activity from your uploaded transaction file.', Insights: 'Useful observations from your spending history.' })[page]; }
function donutGradient(items, total) { let start = 0; const chunks = items.map(item => { const from = start; start += item.value / total * 100; return `${item.color} ${from}% ${start}%`; }); return `conic-gradient(${chunks.join(', ') || '#e9ece8 0 100%'})`; }

export default App;
