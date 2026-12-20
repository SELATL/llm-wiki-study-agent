import { absoluteUrl } from '../api';
import ReactMarkdown from 'react-markdown';
import { stripFrontmatter } from '../lib/derive';

// Obsidian-style [[target|label]] links point into the vault, which this dashboard cannot open.
// Show the label (or the last path segment) as plain text.
function toPlainWikilinks(md: string): string {
  return md.replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, target: string, label?: string) => {
    if (label) return label;
    return target.split('/').pop() ?? target;
  });
}

/**
 * Renders server-generated Markdown. Content is untrusted: react-markdown does not
 * render raw HTML (no rehype-raw), so script or markup in the source is shown as text.
 */
export function Markdown({ source, course }: { source: string; course?: string }) {
  return (
    <div
      className={[
        'space-y-3 text-[15px] leading-7 text-slate-800',
        '[&_h1]:text-2xl [&_h1]:font-bold [&_h1]:text-slate-900',
        '[&_h2]:mt-6 [&_h2]:text-lg [&_h2]:font-semibold [&_h2]:text-slate-900',
        '[&_h3]:mt-4 [&_h3]:font-semibold',
        '[&_ul]:list-disc [&_ul]:pl-6 [&_ol]:list-decimal [&_ol]:pl-6',
        '[&_blockquote]:border-l-4 [&_blockquote]:border-slate-300 [&_blockquote]:pl-3 [&_blockquote]:text-slate-600',
        '[&_code]:rounded [&_code]:bg-slate-100 [&_code]:px-1 [&_code]:font-mono [&_code]:text-[13px]',
        '[&_table]:w-full [&_table]:border-collapse [&_td]:border [&_td]:p-2 [&_th]:border [&_th]:bg-slate-50 [&_th]:p-2 [&_th]:text-left',
        '[&_a]:text-blue-700 [&_a]:underline',
      ].join(' ')}
    >
      <ReactMarkdown components={{
        img: ({ src, alt }) => {
          const path = src?.startsWith('../../assets/') && course
            ? `/api/courses/${course}/files/${src.slice(6)}` : src;
          if (!path || !/^\/api\/courses\/[A-Za-z0-9_-]+\/files\/assets\/vis-[0-9a-f-]+\.png$/.test(path)) return <span>{alt}</span>;
          return <img src={absoluteUrl(path)} alt={alt ?? '공학 시각화'} className="my-3 h-auto max-w-full rounded-xl border border-slate-200 bg-white" loading="lazy" />;
        },
      }}>{toPlainWikilinks(stripFrontmatter(source))}</ReactMarkdown>
    </div>
  );
}


/** Preserve the existing plain-text chat layout, rendering only engine image lines. */
export function ChatMessage({ source }: { source: string }) {
  const parts = source.split(/(^!\[[^\]\n]*\]\(\/api\/courses\/[A-Za-z0-9_-]+\/files\/assets\/vis-[0-9a-f-]+\.png\)$)/m);
  return <div className="space-y-3">{parts.map((part, i) => !part.trim() ? null : i % 2
    ? <Markdown key={i} source={part} />
    : <p key={i} className="whitespace-pre-wrap leading-7 text-slate-800">{part}</p>)}</div>;
}
