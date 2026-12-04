// Автономный HTML открывается по file://. Областные данные добавляются только в локальный отчёт.
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { build } from 'vite';
import react from '@vitejs/plugin-react';

const result = await build({
  configFile: false, plugins: [react()], define: { 'process.env.NODE_ENV': '"production"' },
  build: { write: false, lib: { entry: 'src/pages/real/Orgs.tsx', name: 'DomovoyOrgs', formats: ['iife'] } },
});
const files = (Array.isArray(result) ? result[0] : result).output;
const js = files.find(item => item.type === 'chunk').code.replace(/<\/script/gi, '<\\/script');
const css = files.find(item => item.fileName.endsWith('.css')).source;
const template = await readFile('rating.html', 'utf8');
const html = template.replace('</head>', () => `<style>${css}</style></head>`)
  .replace('<script type="module" src="/src/pages/real/Orgs.tsx"></script>', () => `<script>${js}</script>`);
await mkdir('dist', { recursive: true });
await writeFile('dist/rating.html', html);
