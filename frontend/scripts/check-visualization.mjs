import { build } from 'esbuild';
import { strict as assert } from 'node:assert';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
const temp = mkdtempSync(resolve(tmpdir(), 'study-visual-ui-'));
try {
  const outfile = resolve(temp, 'render.cjs');
  await build({ stdin: {
    contents: `import React from 'react'; import { renderToStaticMarkup } from 'react-dom/server';
import { Markdown, ChatMessage } from './src/components/Markdown';
export function render(source, course, chat=false) { return renderToStaticMarkup(chat ? <ChatMessage source={source}/> : <Markdown source={source} course={course}/>); }`,
    resolveDir: process.cwd(), loader: 'tsx',
  }, bundle: true, platform: 'node', format: 'cjs', outfile, jsx: 'automatic',
    define: { 'import.meta.env.VITE_API_BASE_URL': '"http://127.0.0.1:8000"' } });
  const { render } = createRequire(import.meta.url)(outfile);
  const asset = 'assets/vis-10000000-0000-4000-8000-000000000001.png';
  const url = `/api/courses/01_Sample_Course/files/${asset}`;
  assert.match(render(`![힘](../../${asset})`, '01_Sample_Course'), new RegExp(`src="http://127.0.0.1:8000${url}"`));
  assert.match(render(`원래 *텍스트*\n\n![힘](${url})`, undefined, true), /원래 \*텍스트\*/);
  assert.match(render(`![힘](${url})`, undefined, true), /<img /);
  assert.doesNotMatch(render('![bad](https://example.com/pixel.png)'), /<img /);
  assert.doesNotMatch(render('![bad](file:\/\/etc/passwd)'), /<img /);
  console.log('Visualization UI: exam paths, chat text and images, external image rejection passed.');
} finally { rmSync(temp, { recursive: true, force: true }); }
