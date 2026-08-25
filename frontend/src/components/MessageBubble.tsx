import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import type { MessageOut } from "../types";

interface Props {
  message: MessageOut;
}

// Assistant content renders through react-markdown + rehype-sanitize (default schema) — never
// dangerouslySetInnerHTML — per PROJECT_BRIEF.md's artifact/Markdown security requirement. Raw
// HTML embedded in a message is stripped, not executed.
export function MessageBubble({ message }: Props) {
  const isUser = message.role === "user";

  return (
    <article
      aria-label={`${isUser ? "You" : "Assistant"} said`}
      className={`flex ${isUser ? "justify-end" : "justify-start"}`}
    >
      <div
        className={`max-w-[85%] rounded-lg px-4 py-3 text-sm ${
          isUser ? "bg-neutral-900 text-white" : "border border-neutral-200 bg-white text-neutral-900"
        }`}
      >
        {isUser ? (
          <p className="whitespace-pre-wrap">{message.content}</p>
        ) : (
          <div className="prose prose-sm prose-neutral max-w-none prose-p:my-2 prose-headings:mt-3 prose-headings:mb-1.5">
            <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeSanitize]}>
              {message.content}
            </ReactMarkdown>
          </div>
        )}
        {!isUser && message.provider_used && (
          <p className="mt-2 text-xs text-neutral-400">
            {message.provider_used}
            {message.model_name ? ` · ${message.model_name}` : ""}
          </p>
        )}
      </div>
    </article>
  );
}
