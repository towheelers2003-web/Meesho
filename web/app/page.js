'use client';

import { useCallback, useEffect, useState } from 'react';
import { supabase } from '../lib/supabase';
import Login from '../components/Login';
import Upload from '../components/Upload';
import ProductList from '../components/ProductList';
import ProductDetail from '../components/ProductDetail';
import CatalogEditor from '../components/CatalogEditor';
import Settings from '../components/Settings';
import CatalogGenerator from '../components/CatalogGenerator';
import UploadQueue from '../components/UploadQueue';
import CatalogStatus from '../components/CatalogStatus';
import Inventory from '../components/Inventory';
import Orders from '../components/Orders';
import Returns from '../components/Returns';
import Payments from '../components/Payments';
import Analytics from '../components/Analytics';
import Manager from '../components/Manager';

const TABS = [
  { id: 'home', label: 'Home', icon: '🏠' },
  { id: 'upload', label: 'Upload', icon: '📷' },
  { id: 'catalogs', label: 'Catalogs', icon: '📦' },
  { id: 'more', label: 'More', icon: '☰' },
];

const FILTERS = [
  { id: 'queue', label: 'Queue', statuses: ['queued', 'processing'] },
  { id: 'completed', label: 'Completed', statuses: ['completed'] },
  { id: 'published', label: 'Published', statuses: ['published'] },
  { id: 'failed', label: 'Failed', statuses: ['failed'] },
];

const SOON = [
  { name: 'Orders', phase: 6 },
  { name: 'Inventory', phase: 6 },
  { name: 'Returns', phase: 7 },
  { name: 'Analytics', phase: 7 },
];

export default function App() {
  const [session, setSession] = useState(null);
  const [ready, setReady] = useState(false);
  const [tab, setTab] = useState('home');
  const [filter, setFilter] = useState('queue');
  const [refreshKey, setRefreshKey] = useState(0);
  const [counts, setCounts] = useState({});
  const [openId, setOpenId] = useState(null);
  const [catalogId, setCatalogId] = useState(null);
  const [showSettings, setShowSettings] = useState(false);
  const [showGen, setShowGen] = useState(false);
  const [showQueue, setShowQueue] = useState(false);
  const [showStatus, setShowStatus] = useState(false);
  const [showInv, setShowInv] = useState(false);
  const [showOrders, setShowOrders] = useState(false);
  const [showReturns, setShowReturns] = useState(false);
  const [showPay, setShowPay] = useState(false);
  const [showAnalytics, setShowAnalytics] = useState(false);
  const [showManager, setShowManager] = useState(false);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setReady(true);
    });
    const { data: sub } = supabase.auth.onAuthStateChange((_event, s) => setSession(s));
    return () => sub.subscription.unsubscribe();
  }, []);

  const loadCounts = useCallback(async () => {
    const { data } = await supabase.from('products').select('status');
    const c = {};
    (data || []).forEach((p) => { c[p.status] = (c[p.status] || 0) + 1; });
    setCounts(c);
  }, []);

  useEffect(() => {
    if (session) loadCounts();
  }, [session, refreshKey, loadCounts]);

  const refresh = useCallback(() => setRefreshKey((k) => k + 1), []);

  if (!ready) return <div className='center'>Loading...</div>;
  if (!session) return <Login />;

  const queueCount = (counts.queued || 0) + (counts.processing || 0);
  const stats = [
    { id: 'queue', label: 'In queue', value: queueCount },
    { id: 'completed', label: 'Completed', value: counts.completed || 0 },
    { id: 'published', label: 'Published', value: counts.published || 0 },
    { id: 'failed', label: 'Failed', value: counts.failed || 0 },
  ];
  const activeFilter = FILTERS.find((f) => f.id === filter);

  return (
    <div className='app'>
      <header className='top'>
        <h1>Meesho AI Manager</h1>
      </header>

      <main className='content'>
        {catalogId ? (
          <CatalogEditor
            key={catalogId}
            productId={catalogId}
            onBack={() => { setCatalogId(null); refresh(); }}
            onChanged={refresh}
          />
        ) : showReturns ? (
          <Returns onBack={() => setShowReturns(false)} />
        ) : showManager ? (
          <Manager onBack={() => setShowManager(false)} />
        ) : showAnalytics ? (
          <Analytics onBack={() => setShowAnalytics(false)} />
        ) : showPay ? (
          <Payments onBack={() => setShowPay(false)} />
        ) : showOrders ? (
          <Orders onBack={() => setShowOrders(false)} />
        ) : showInv ? (
          <Inventory onBack={() => setShowInv(false)} />
        ) : showStatus ? (
          <CatalogStatus onBack={() => setShowStatus(false)} onEdit={(id) => { setShowStatus(false); setCatalogId(id); }} />
        ) : showQueue ? (
          <UploadQueue onBack={() => setShowQueue(false)} />
        ) : showGen ? (
          <CatalogGenerator onBack={() => setShowGen(false)} />
        ) : showSettings ? (
          <Settings onBack={() => setShowSettings(false)} />
        ) : openId ? (
          <ProductDetail
            productId={openId}
            onBack={() => { setOpenId(null); refresh(); }}
            onChanged={refresh}
            onOpenCatalog={(id) => { setOpenId(null); setCatalogId(id); }}
          />
        ) : (
          <div>
            {tab === 'home' && (
              <div>
                <div className='grid'>
                  {stats.map((s) => (
                    <button
                      key={s.id}
                      className='stat'
                      onClick={() => { setFilter(s.id); setTab('catalogs'); }}
                    >
                      <b>{s.value}</b>
                      <span>{s.label}</span>
                    </button>
                  ))}
                </div>
                <button className='btn' onClick={() => setTab('upload')}>📷 Upload product photos</button>
                <div className='card'>
                  <h2>Your catalog</h2>
                  <p className='muted'>
                    Open a product under Catalogs to clean up its photos, then tap Open catalog to
                    add the title, sizes and price.
                  </p>
                </div>
              </div>
            )}

            {tab === 'upload' && <Upload onDone={refresh} />}

            {tab === 'catalogs' && (
              <div>
                <div className='chips'>
                  {FILTERS.map((f) => (
                    <button
                      key={f.id}
                      className={'chip' + (filter === f.id ? ' active' : '')}
                      onClick={() => setFilter(f.id)}
                    >
                      {f.label}
                    </button>
                  ))}
                </div>
                <ProductList
                  statuses={activeFilter.statuses}
                  refreshKey={refreshKey}
                  onChanged={refresh}
                  onOpen={(id) => setOpenId(id)}
                />
              </div>
            )}

            {tab === 'more' && (
              <div>
                <button className='btn' onClick={() => setShowGen(true)}>📤 Meesho catalog files</button>
                <button className='btn' onClick={() => setShowQueue(true)}>📋 Upload queue</button>
                <button className='btn' onClick={() => setShowStatus(true)}>🔎 Catalog status</button>
                <button className='btn' onClick={() => setShowInv(true)}>📦 Inventory</button>
                <button className='btn' onClick={() => setShowOrders(true)}>🚚 Orders</button>
                <button className='btn' onClick={() => setShowReturns(true)}>↩️ Returns and RTO</button>
                <button className='btn' onClick={() => setShowPay(true)}>💰 Payments</button>
                <button className='btn' onClick={() => setShowAnalytics(true)}>📊 Sales and profit</button>
                <button className='btn' onClick={() => setShowManager(true)}>🤖 AI Manager</button>
                <button className='btn secondary' onClick={() => setShowSettings(true)}>⚙️ Settings</button>
                {SOON.map((m) => (
                  <div className='card' key={m.name}>
                    <h2>{m.name}</h2>
                    <p className='muted'>Coming in Phase {m.phase}.</p>
                  </div>
                ))}
                <button className='btn secondary' onClick={() => supabase.auth.signOut()}>
                  Sign out
                </button>
              </div>
            )}
          </div>
        )}
      </main>

      <nav className='tabbar'>
        <div className='tabbar-inner'>
          {TABS.map((t) => (
            <button
              key={t.id}
              className={'tab' + (tab === t.id && !openId && !catalogId && !showSettings && !showGen && !showQueue && !showStatus && !showInv && !showOrders && !showReturns && !showPay && !showAnalytics && !showManager ? ' active' : '')}
              onClick={() => { setOpenId(null); setCatalogId(null); setShowSettings(false); setShowGen(false); setTab(t.id); }}
            >
              <span className='icon'>{t.icon}</span>
              {t.label}
            </button>
          ))}
        </div>
      </nav>
    </div>
  );
}
