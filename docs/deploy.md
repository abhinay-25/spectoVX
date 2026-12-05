# Deploying CausalTwin

Two links, both from this repository:

| Link | What it is | Cost |
|---|---|---|
| Live engine (Google Cloud Run) | the real engine: live incidents, Break-it, Invent a system, Your data | Cloud Run free tier |
| Recorded demo (GitHub Pages) | a recorded live session replayed in the browser; no server, opens instantly | free |

## Live engine on Google Cloud Run (one command)

1. Open https://console.cloud.google.com, sign in, and create a project (any name). Cloud Run needs a billing
   account on the project; the free tier (180,000 vCPU-seconds and 360,000 GiB-seconds a month) covers judging.
   To be safe, set a budget alert: Billing -> Budgets & alerts -> e.g. 5 USD.
2. Open **Cloud Shell** (the `>_` icon, top right). Paste:

```bash
gcloud config set builds/timeout 3600 && \
git clone https://github.com/abhinay-25/spectoVX.git && cd spectoVX && \
gcloud run deploy causaltwin --source . --region asia-south1 \
  --cpu 2 --memory 2Gi --no-cpu-throttling --max-instances 1 --min-instances 0 \
  --timeout 3600 --concurrency 80 --allow-unauthenticated
```

   Answer **Y** when it asks to enable APIs and to create an Artifact Registry repository. The first build takes
   about 10-15 minutes: it learns the demo scenarios' causal graphs ahead of time so visitors do not wait.
3. It prints `Service URL: https://causaltwin-....run.app`. That is the live link.

To update after a push: in Cloud Shell, `cd spectoVX && git pull` and run the same `gcloud run deploy` command.

Why these settings:
- `--max-instances 1`: sessions live in the server's memory, so every visitor must reach the same instance.
- `--no-cpu-throttling`: the engine works in the background (learning graphs, the live loop) between requests.
- `--min-instances 0`: no cost while nobody is using it. The first visit after a quiet spell takes about 10-20 s
  to start; open the link once yourself before judging.
- `--timeout 3600`: the live view is one long-lived stream; the web app reconnects on its own if it is cut.

Uploaded systems are kept on the instance's disk, which Cloud Run clears when the instance stops; a judge who
returns later re-uploads (the demo, the factory and invented systems are rebuilt automatically).

## Recorded demo on GitHub Pages

One-time: repository **Settings -> Pages -> Source: GitHub Actions**. Every push to main then rebuilds it
(`.github/workflows/pages.yml`). The address is `https://abhinay-25.github.io/spectoVX/`.

## Local

`docker compose up` (see README), or the `Dockerfile` at the root for the same single container as Cloud Run:
`docker build -t causaltwin . && docker run -p 7860:7860 causaltwin`.
