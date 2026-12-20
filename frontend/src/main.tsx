import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './index.css';

document.title = import.meta.env.VITE_DISPLAY_NAME + ' LLM Wiki · 학습 대시보드';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
