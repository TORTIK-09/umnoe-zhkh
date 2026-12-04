import { createContext, useContext, useState } from 'react';
import type { ReactNode } from 'react';
import type { Theme } from './lib';

const ThemeContext = createContext<{ theme: Theme; setTheme: (theme: Theme) => void }>({ theme: 'light', setTheme: () => {} });

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setSelectedTheme] = useState<Theme>(() => document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');

  function setTheme(next: Theme) {
    document.documentElement.dataset.theme = next;
    setSelectedTheme(next);
    try { localStorage.setItem('domovoy-theme', next); } catch { /* Storage is optional. */ }
  }

  return <ThemeContext.Provider value={{ theme, setTheme }}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  return useContext(ThemeContext);
}
