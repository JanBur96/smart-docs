# Smart Docs

Self-hosted AI layer on top of Paperless-ngx. Classifies and tags German paperwork automatically using a local LLM, so I (or you) can stop doing it by hand.

## Why

Got fed up with renaming every scanned document by hand. Paperless-ngx already handles OCR, storage, search, and all the weird parts. Its built-in matching is regex + keyword based though, and pretty rough on real-world German documents with messy layouts. So I bolted a local LLM onto it.

Everything stays on the hardware. No cloud, no subscription, no one else ever sees the tax returns or whatever you put in there.

## What it does

Paperless consumes a PDF, runs OCR, and stores it. Smart Docs then:

1. Polls Paperless for docs without an `ai-processed` tag
2. Sends the OCR text to Ollama (Mistral Nemo 12B on my main PC - it's good for german stuff)
3. Gets back structured JSON: category, correspondent, document date, amount, suggested title, tags, confidence score
4. Writes the metadata back via the Paperless REST API
5. Anything below a confidence threshold gets a `needs-review` tag and nothing else is touched

Routine stuff gets filed without me thinking about it. Anything odd ends up in a review queue - sounds good, right?

## Stack

- Paperless-ngx for document management, OCR, storage, full-text search
- PostgreSQL 16, Redis 7, Tika, Gotenberg (standard Paperless dependencies)
- Python 3.12 for the AI service: `httpx`, `instructor`, `pydantic`, `loguru`
- Ollama with Mistral Nemo 12B (Q5_K_M) running on an RTX 5080
- Docker Compose wraps all of it
- Syncthing moves scans from my phone into the consume folder
- Cloudflare Tunnel for access from outside the home network

## Running it

Need Docker and a reachable Ollama instance (anything with 12GB+ VRAM).

```bash
git clone <this repo>
cd smart-docs
cp .env.example .env
# fill in secrets. generate them with:
#   openssl rand -base64 24   # POSTGRES_PASSWORD
#   openssl rand -base64 50   # PAPERLESS_SECRET_KEY
docker compose up -d
```

Then open http://localhost:8000, log in with the admin credentials from your `.env`, and grab an API token from your profile page. That token is what the AI service uses (see `ai-service/.env.example` once that part lands).

First start downloads the German OCR language pack, so wait a minute or two before doing anything.

## Status

Work in progress. Rough state:

- [x] Paperless stack running in compose
- [x] Taxonomy, custom fields, document types defined
- [ ] AI service classification loop
- [ ] Confidence gating and review queue behavior
- [ ] Svelte review UI (planned for v1.5)
- [ ] RAG search across the archive (v2)

Half of this will probably change once I actually use it for a while. At least half of this.

## Why not just use Paperless's built-in classifier

Paperless has a matcher based on keywords and an ML classifier that trains on your own corpus. It works, sort of. For me it had three problems:

1. You need to hand-tag a few hundred docs first to train it meaningfully
2. It only assigns tags and correspondents. No structured extraction (amounts, dates, IBANs)
3. Quality plateaus fast, and a new invoice layout trips it up

An LLM does zero-shot classification on the first document, extracts fields into typed Pydantic models, and handles Bürokratie-German well enough out of the box. Tradeoff is you need a GPU with enough VRAM.

## Notes

- Tuned for German-language documents (`PAPERLESS_OCR_LANGUAGE=deu+eng`). Other languages work but would need prompt adjustments.
- LLMs will happily hallucinate things like IBANs and amounts if you let them. The prompt forces extraction-only for critical fields (no generation), and there are regex validators on top before anything gets written back to Paperless.
- `consume/` and `export/` are bind-mounted so Syncthing can reach them. `data/` and `media/` stay as Docker volumes since Paperless owns them internally.
- `PAPERLESS_SECRET_KEY` can't be rotated without invalidating every session and password hash. Generate it once, store it properly, don't touch it again.

## Potential future features

- **Ask your documents** - RAG over the whole files
- **Related docs** - Finding documents that might relate to an other document
- **Push notifications** - For docs which need reviewing
- **Duplicate warner** - Like the name says

## License

MIT