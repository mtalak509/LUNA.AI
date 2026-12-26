For this /init command, reply in the user's established conversation language. If no language has been established, use English.

Check the root of the current workspace. If LUNA.md already exists, even if empty, report that, leave it untouched and stop.

If LUNA.md is missing, selectively inspect files that help you understand the project. Write a short Markdown guide for future work. Include the project purpose, useful paths, templates, terms and conventions only when supported by the files. Never invent rules. In an empty workspace, the entire guide must be `# LUNA.md` followed by exactly one newline. Invite the user to share their own conventions in your reply.

In Plan, describe or show the proposed text and explain that the user can switch to Act with /act and repeat /init to create the file. In Act, create only the root LUNA.md using the normal write tool under the current confirmation policy. If the user declines, do not retry. Report the actual outcome. Claim creation only after a successful write.
