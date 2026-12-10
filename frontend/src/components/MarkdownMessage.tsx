import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';

const components: Components = {
  a: ({ href, children, title }) => (
    <a
      href={href}
      title={title}
      target="_blank"
      rel="noopener noreferrer"
      className="font-medium text-emerald-700 underline decoration-emerald-300 underline-offset-2 transition-colors hover:text-emerald-800"
    >
      {children}
    </a>
  ),
  img: ({ src, alt, title }) => (
    <img
      src={src}
      alt={alt ?? ''}
      title={title}
      loading="lazy"
      className="max-h-72 rounded-xl border border-stone-200 object-cover"
    />
  ),
  table: ({ children }) => (
    <div className="overflow-x-auto rounded-xl border border-stone-200">
      <table>{children}</table>
    </div>
  ),
};

interface MarkdownMessageProps {
  content: string;
}

/**
 * GitHub-flavored markdown for assistant answers. Lists of care tips, adoption
 * centers and social accounts arrive as markdown, and every link opens in a new
 * tab with ``noopener noreferrer``.
 */
export function MarkdownMessage({ content }: MarkdownMessageProps) {
  return (
    <div className="chat-markdown">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {content}
      </ReactMarkdown>
    </div>
  );
}
