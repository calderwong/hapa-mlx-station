# H3 provenance

- **Owned:** Hapa job contract, persistence, service API, CLI, session integration, UI controller, admission policy, artifact manifest and tests.
- **Integrated:** [VPIPE](https://github.com/tgo-app-dev/vpipe), tgo-app-dev, commit `db8960d6cb4d0a4976c58101948e68fe5b3a71f7`. The independently built upstream runtime executes inference. Upstream license and source remain in its checkout. No upstream benchmark is claimed as a Hapa result.
- **Adapted:** Pipeline wiring follows VPIPE's documented H3 stages and first/last/reference examples. Hapa emits the graphs from typed jobs. No VPIPE browser/server wrapper is used.
- **Upstream models:** [MiniMax-AI/MiniMax-H3](https://github.com/MiniMax-AI/MiniMax-H3) and [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3). The Hugging Face model metadata identifies the MiniMax H3 Community License Agreement. Consult the upstream model card/license for applicable terms; Hapa source licensing does not relicense the model.
- **Integrated design:** Hapa Design Guild's `hapa-neon.css`, `hapa-card.css` and `hapa-transitions.css` are copied with their source comments intact. UI changes map media identity, activity and error states onto those tokens.

Model revision, tokenizer revision, byte sizes and SHA-256 digests are runtime preparation receipts. Prompt/input/output provenance is persisted per job. Runtime models and generated media are excluded from the source repository.
