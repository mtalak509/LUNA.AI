# 030. Let providers prepare session history for storage and replay

- id: 030
- status: done
- source: own
- value: high

## Why

LUNA builds a fresh LangChain graph for every user turn. The graph can complete
several tool calls using its live state. The next turn starts from messages
reconstructed from the local journal. A conversation must survive that boundary,
including when the user closes LUNA and reopens the session.

Before [022](022-luna-setup.md), the agent already removed transient reasoning
blocks before saving messages. OpenRouter used Chat Completions, where our
requests paired tool calls with results by call ID. Adding direct OpenAI support
through Responses introduced a second kind of identifier for individual output
items. The shared history transformation retained these IDs after removing
reasoning. A successful tool loop could therefore leave history that failed on
the next request.

## Progress

The bound provider selects a history policy from `core/providers/history.py`.
Bootstrap supplies the same policy to the main agent and its helpers. Offline
tests capture Responses and Chat Completions requests after reopening a
synthetic journal. The proposed live restart check awaits separate approval.

## Incident and evidence

On 2026-12-18, an OpenAI session explored a repository successfully. During a
later turn the shell tool rejected six calls containing an explicit null task ID.
The model continued, used reasoning for the first time in the recorded session
and returned a final answer. The next four user messages received no answer,
including after a restart. A fresh session worked.

The last failed attempt logged HTTP 400 with `OpenAIInvalidRequestError`.
The earlier failures exposed only a generic error. The journal was readable
and all 23 tool calls had matching results. Replaying the same request offline
after the fix removed six message item IDs and 23 function item IDs. The rest
of the request, including all call/result links, stayed identical. The user
then confirmed that the original session worked again.

The evidence points to replaying item IDs without their associated reasoning.
The server's exact rejection reason was unavailable. The shell validation
failure is a separate issue. See [029](../029-session-logging.md) for diagnostics.

## What changes

- Keep the working fix from `762d6e1`, extracted into
  `core/agent/message_history.py` in `92fecda`. Move responsibility for the
  transformations to the provider selected by the session binding.
- Let providers share implementations when their protocols agree. OpenAI
  Compatible must select behavior by its configured API type.
- Keep graph execution, journal I/O, recovery and compaction in the agent.
  Keep provider field names and item ID rules outside the agent.
- Preserve live tool loops, visible answers, call/result links and existing
  journals. Verify the outgoing request after a restart on a synthetic copy
  of the failure pattern. Include a Chat Completions control.

## Why this is LUNA

Users own local conversations and can resume them with their bound model.
Adding a provider should require no changes to the agent's turn loop or the
session file format.

## Out of scope

Changing reasoning retention, rewriting saved sessions, automatic retries,
provider switching, shell argument validation, CLI history rendering, the
logging redesign and server-specific streaming patches.
