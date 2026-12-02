import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  BarChart3,
  Bot,
  FlaskConical,
  Home,
  Leaf,
  Map as MapIcon,
  Menu,
  X,
} from 'lucide-react';
import HomeOverview from './components/HomeOverview.jsx';
import EnvironmentStudio from './components/EnvironmentStudio.jsx';
import AutonomousDashboard from './components/AutonomousDashboard.jsx';
import TrainingEvalLab from './components/TrainingEvalLab.jsx';
import ResultsDashboard from './components/ResultsDashboard.jsx';
import { parseHashRoute, routeToHash } from './utils/homeHelpers.js';
import './style.css';

const NAV_ITEMS = [
  { id: 'home', label: 'Home', Icon: Home },
  { id: 'studio', label: 'Environment', Icon: MapIcon },
  { id: 'lab', label: 'Train Agent', Icon: FlaskConical },
  { id: 'autonomous', label: 'Simulation', Icon: Bot },
  { id: 'results', label: 'Results', Icon: BarChart3 },
];

function RootApp() {
  const [route, setRoute] = useState(() => parseHashRoute(window.location.hash));
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    const onHashChange = () => {
      setRoute(parseHashRoute(window.location.hash));
      setMobileNavOpen(false);
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  function navigate(nextRoute) {
    window.location.hash = routeToHash(nextRoute);
    setRoute(nextRoute);
    setMobileNavOpen(false);
  }

  let view = null;
  if (route === 'studio') {
    view = <EnvironmentStudio navTabs={null} />;
  } else if (route === 'lab') {
    view = <TrainingEvalLab navTabs={null} />;
  } else if (route === 'autonomous') {
    view = <AutonomousDashboard navTabs={null} />;
  } else if (route === 'results') {
    view = <ResultsDashboard />;
  } else {
    view = <HomeOverview onNavigate={navigate} />;
  }

  return (
    <div className="app-shell">
      <div className="mobile-nav-bar">
        <button
          type="button"
          className="mobile-brand-btn"
          onClick={() => navigate('home')}
        >
          <Leaf size={16} />
          <span>EcoSweep</span>
        </button>
        <button
          type="button"
          className="mobile-menu-btn"
          aria-expanded={mobileNavOpen}
          aria-label={mobileNavOpen ? 'Close navigation menu' : 'Open navigation menu'}
          onClick={() => setMobileNavOpen((v) => !v)}
        >
          {mobileNavOpen ? <X size={18} /> : <Menu size={18} />}
          <span>Menu</span>
        </button>
      </div>

      <aside
        className={`app-sidebar ${mobileNavOpen ? 'open' : ''}`}
        aria-label="Primary navigation"
      >
        <button
          type="button"
          className="sidebar-brand"
          onClick={() => navigate('home')}
        >
          <span className="brand-mark">
            <Leaf size={16} />
          </span>
          <span>
            <b>EcoSweep</b>
            <small>KIET Campus RL</small>
          </span>
        </button>

        <nav className="sidebar-nav">
          {NAV_ITEMS.map(({ id, label, Icon }) => (
            <button
              key={id}
              type="button"
              className={`sidebar-link ${route === id ? 'active' : ''}`}
              aria-current={route === id ? 'page' : undefined}
              onClick={() => navigate(id)}
            >
              <Icon size={16} />
              <span>{label}</span>
            </button>
          ))}
        </nav>
      </aside>

      <div className="app-content">{view}</div>
    </div>
  );
}

createRoot(document.getElementById('root')).render(<RootApp />);
