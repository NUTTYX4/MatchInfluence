# MatchInfluence agent toolchain

Open this repository as the workspace in Codex or Antigravity. Both clients read the 29 skill manifests under `.agents/skills/`. The inventory links to each installed skill and its pinned source. Before editing code, read the repository instructions and project state. [Inventory](../SKILLS_INVENTORY.md) · [Agent instructions](../AGENTS.md) · [Project state](PROJECT_STATE.md)

## Choosing a workflow

| Task | Project skills |
|---|---|
| Design, plan, implement and verify | Use the relevant Superpowers workflow. The project includes the sibling helper required by `executing-plans`. |
| Defensive code review and threat modeling | `security-best-practices` for implementation guidance, `security-threat-model` for assets, trust boundaries and mitigations. |
| Pull requests, CI and browser testing | `gh-address-comments`, `gh-fix-ci` and `playwright`. |
| PostgreSQL performance | `supabase-postgres-best-practices` applies to the project's existing PostgreSQL database. |
| React and interface audits | `vercel-react-best-practices` for React performance and `web-design-guidelines` for accessibility and interface behavior. |
| Frontend design | Hallmark for a new design, Unslop for an existing interface, 21st for catalog references, Hairline for an interactive illustration. Astryx applies when the team chooses its React design system. |
| Deployment | `use-railway` and `vercel-deploy` are available for expressly authorized deployments. Vercel's anonymous preview helper archives and uploads the selected directory. |
| Resuming and handing off work | `project-continuity` maintains the status, backlog, test evidence and handoff through short, incremental updates. |

The user-level Superpowers installation and the Vercel plugin cover some of the same tasks. Refer to the project skill by its inventory link when the exact revision matters. A new Codex session loads the workspace catalog. Antigravity CLI supports `/skills reload`. The IDE lists active skills under **Customizations → Skills**. [Codex skills](https://developers.openai.com/codex/skills/) · [Antigravity skills](https://antigravity.google/docs/skills)

## 21st MCP

The clients use the unified Streamable HTTP endpoint `https://21st.dev/api/mcp` with the `x-api-key` header. Codex's live catalog check succeeded. Antigravity lists the server in its native configuration. The IDE connection still needs a native status check. The upstream package called Magic is a compatibility proxy for stdio clients. [Official installation guide](https://github.com/21st-dev/magic-mcp/blob/6b5299e8a83ceffa73d4fc4e148905bb3eeeeb55/llms-install.md)

For a new machine or a rotated key, obtain the key through the provider and set `API_KEY_21ST` under Windows **Environment Variables → User variables**. Reopen the client so it inherits the variable. Keep the value out of shell history, application files and shared settings. [21st key setup](https://21st.dev/mcp)

The Codex user configuration uses the following reference.

```toml
[mcp_servers.21st]
url = "https://21st.dev/api/mcp"
env_http_headers = { "x-api-key" = "API_KEY_21ST" }
```

Antigravity's current user-level registration uses the header reference from 21st's manifest, `${API_KEY_21ST}`. In the IDE, choose **… → MCP Servers**, reload **21st**, and look for the `search` tool. If the panel reports unauthorized after restarting with the environment variable available, set the credential in the client's private per-user MCP configuration using the documented `headers.x-api-key` field and reload. A literal placeholder sent directly over HTTP is rejected. [21st manifest](https://github.com/21st-dev/magic-mcp/blob/6b5299e8a83ceffa73d4fc4e148905bb3eeeeb55/.mcp.json) · [Antigravity MCP configuration](https://antigravity.google/docs/mcp)

## Local prerequisites

- GitHub's PR helpers require the GitHub CLI and Python. Install GitHub CLI with `winget install --id GitHub.cli -e`, reopen the shell and run `gh auth login` for an account with access to the intended repository. [GitHub CLI](https://cli.github.com/)
- Live Railway work requires its CLI and an authorized project. When that work is approved, install the official CLI and run `railway login`. Vercel's account-linked CLI workflow uses `vercel login`. The installation checks used local skill files and MCP registration only. [Railway CLI](https://docs.railway.com/guides/cli) · [Vercel CLI](https://vercel.com/docs/cli)
- From PowerShell, the OpenAI Playwright skill can use `npx.cmd --package @playwright/cli playwright-cli`. With a recent Playwright distribution, `playwright cli` exposes the same command family. The cached distribution and local Chrome passed a CLI smoke test. To use the upstream Bash wrapper in this checkout, run `bash .agents/skills/playwright/scripts/playwright_cli.sh` from Git Bash. [Playwright CLI](https://github.com/microsoft/playwright-cli)
- Hallmark includes its 50 theme references, previews and browser verification workflow. Its capture helper requires Puppeteer or Puppeteer Core and Chrome. Hairline's two skills share a build engine. Unslop's optional screenshot and video helpers require Playwright and a browser, plus ffmpeg for video.
- Astryx provides design, accessibility and component guidance for React 19+ with StyleX. Defer the core, theme and version-aligned CLI packages until the frontend phase. [Astryx integration](https://github.com/meta/astryx/tree/ba417ab01e66e43f2a41c73af42ba1b5f4a03fcf)

## Updating a skill

Use the inventory's official repository, exact source directory and revision to reproduce an installation. For updates, review the proposed revision's `SKILL.md`, bundled scripts, dependencies, install instructions and license before copying. The official Codex skill-installer accepts `--repo`, `--ref`, `--path` and `--dest`. Retain license notices that live outside the skill directory and check sibling dependencies. Validate the complete installed directory and client discovery, then record the revision and evidence in the inventory. [Official Codex installer](https://github.com/openai/skills/tree/49f948faa9258a0c61caceaf225e179651397431/skills/.system/skill-installer)
