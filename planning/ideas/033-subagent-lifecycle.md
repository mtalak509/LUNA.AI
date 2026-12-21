# 033. Launch, list and collect subagent tasks

- id: 033
- status: accepted
- source: own
- priority: maximum
- value: maximum

## Why

Today `delegate_to_subagent` returns only when the subagent finishes. The main
agent cannot use the same call to start work, continue its own investigation
and collect the result later. For example, it could review a report's structure
while two subagents independently check figures and contracts.

Separate discovery matters after context compaction. The main agent can recover
task IDs, states and logical paths without loading every report into context.
Once it needs a particular result, it can wait for that task without spending
model calls polling the entire list.

## What changes

The main agent starts a self-contained task in a fresh context and receives an
ID immediately. It can list the session's subagents with their IDs, logical
paths and states (`running`, `done`, `failed`). It can retrieve or await a
specific result by ID, preserving the existing `{summary, artifacts}` contract
for completed work.

### Agreed direction (original wording)

> Моё итоговое предложение
>
> Зафиксировать три инструмента:
>
> | Инструмент | Ответственность |
> |---|---|
> | agent_run | Запустить выполнение |
> | agent_list | Получить состояние исполнителей |
> | agent_callback | Получить результат или дождаться его |
>
> Под ними реализовать сессионный SubagentManager, аналогичный существующему ShellManager. Выполнение оставить на asyncio.Task, состояние и результаты хранить на файловой системе.
>
> Единственное, что я бы предложил дополнительно обсудить, — должен ли главный агент автоматически узнавать о завершении субагента.
>
> Есть два подхода:
>
> - Pull — главный агент самостоятельно вызывает AgentList и AgentCallback.
> - Push — при завершении субагента в рабочий контекст главного агента добавляется краткое уведомление о готовности результата.

### Open question

Should completion be discovered on demand, announced automatically, or both?
Leave the delivery mechanism open. A shared event bus may become relevant if
other session activities also need to announce changes.

## Why this is LUNA

The main agent decides which work can proceed independently and when to use
each result. Session ownership keeps task state and results on disk alongside
the existing artifacts. The main context only needs the results it selects.

## Out of scope

Detailed implementation, a choice of event transport, and changes to how
the main agent copies files into the project (see [009](archive/009-prompt-tool-contradictions.md)).
