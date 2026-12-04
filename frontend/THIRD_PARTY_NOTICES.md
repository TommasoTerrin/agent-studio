# Third-party notices

## vercel/chatbot (Chat SDK template) and AI Elements patterns

- Source: <https://github.com/vercel/chatbot>, commit `a8989b5`
- License: Apache License 2.0 (<https://www.apache.org/licenses/LICENSE-2.0>)
- Copyright 2024 Vercel, Inc.

Adapted files (each also carries a header comment). They were modified for this project: Auth.js,
Drizzle, Blob storage, model selector, votes, branching, tooltips and the `motion` dependency were
removed, styling follows this project's design tokens, and they are typed against `ai@7`.

| This project | Derived from |
|---|---|
| `src/components/chat/conversation.tsx` | `components/ai-elements/conversation.tsx` |
| `src/components/chat/message.tsx` | `components/ai-elements/message.tsx` |

The conversation history sidebar, brief composer, run status, artifact card and preview panel are
original to this project; they follow the same layout ideas (history list, scrolling message log,
side panel) but contain no copied code.

Licensed under the Apache License, Version 2.0; you may obtain a copy of the License at
<https://www.apache.org/licenses/LICENSE-2.0>. Unless required by applicable law or agreed to in
writing, software distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
