# Synthesis AI Research Platform

**[▶ Demo video (4½ min, 24 MB download)](https://github.com/raunakkumar2005/Synthesis/raw/main/demo/synthesis-demo.mp4)**

![Synthesis landing page](docs/screenshots/landing.png)

| Every cited claim is checked against its source | Drafts are checked for contradicted claims |
| --- | --- |
| ![A report with a claim open beside the quotation that supports it](docs/screenshots/claim-check.png) | ![A draft check showing one contradicted and one partly supported sentence](docs/screenshots/draft-check.png) |
| **Evidence table across papers** | **Map of where papers disagree** |
| ![A table of each paper's method, sample and main finding](docs/screenshots/evidence-table.png) | ![Three positions on one question, each with a quotation from its paper](docs/screenshots/disagreement-map.png) |

**Built with** React 19, TypeScript, Tailwind CSS, FastAPI, SQLite, PyTorch, Docker and GitHub Actions.

Synthesis is a literature review and research workspace. Start with a research question, search scholarly sources and add your own papers, then generate a report with citations. Use projects to organize research runs, uploaded files, and analyses.

- Check drafts by matching citations to papers and reviewing whether the sources support individual claims.
- Build evidence tables, map disagreements across papers, and practice viva questions.
- Share reports or draft checks with supervisors for comments.
- Schedule updates to a literature review to check for new papers and retractions.

## Run locally

In Figma Make, open the preview panel to use the running Vite server. Outside Figma Make, use Node.js 22 and pnpm 10.34.3 as specified in [`.mise.toml`](.mise.toml), then run these commands from the project root.

```sh
pnpm install
pnpm dev
```

Open [http://localhost:8443](http://localhost:8443) or use the port set in `PORT`.

Sign-in and research workflows require the FastAPI backend. Follow the [backend setup guide](server/README.md#run) to configure it and start it on port `8000`. Vite proxies `/api` HTTP and WebSocket requests to `http://127.0.0.1:8000` during development. Set `VITE_API_URL` in the frontend environment if the API runs at another origin.

## Frontend commands

| Command | Purpose |
| --- | --- |
| `pnpm dev` | Start the Vite development server with hot reload |
| `pnpm build` | Build the frontend into `dist/` |
| `pnpm preview` | Serve the built frontend locally |
| `pnpm format` | Format project files with oxfmt |

## Project layout

| Path | Contents |
| --- | --- |
| [`src/`](src/) | React and TypeScript frontend, styled with Tailwind CSS v4 |
| [`server/`](server/README.md) | FastAPI backend, research pipeline, and API reference |
| [`rag-reranker-crossencoder/`](rag-reranker-crossencoder/README.md) | Local reranker and model card |
