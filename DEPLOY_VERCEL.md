# Deploying ATLAS to Vercel

Production-ready static site + Python serverless API. Deploys in about two minutes.

---

## What gets deployed

| Path | Purpose | Runtime |
|------|---------|---------|
| `public/index.html` | Landing page + live dashboard | Static |
| `api/health.py` | Health check | Python (stdlib) |
| `api/network.py` | Network + architecture stats | Python (stdlib) |
| `api/proof.py` | Create contribution proof | Python (stdlib) |
| `api/mint.py` | Mint ATLAS (4-year halving) | Python (stdlib) |

**Design choice:** the serverless handlers use **only the Python standard library**.
No numpy, no ORM, no dependency resolution — so cold starts stay under a second and
Vercel never fails the build on a version conflict. The full 31-layer engine in `src/`
remains available for Docker / Kubernetes / VM deployments.

---

## Option A — Deploy from the GitHub repo (no CLI)

1. Go to [vercel.com/new](https://vercel.com/new)
2. Click **Import Git Repository** and select `KOSASIH/earth-os-atlas`
3. On the configure screen:
   - **Framework Preset**: `Other`
   - **Root Directory**: `./` (leave default)
   - **Build Command**: leave empty
   - **Output Directory**: `public`
   - **Install Command**: leave empty
4. Click **Deploy**

Vercel auto-detects `api/*.py` as Python functions and `vercel.json` supplies the
routing, CORS headers, and security headers.

---

## Option B — Deploy from the CLI

```bash
npm i -g vercel
cd earth-os-atlas
vercel login
vercel          # preview deployment
vercel --prod   # production
```

---

## Verify the deployment

```bash
# 1. Health
curl https://<your-domain>/api/health.py

# Expected
# {"status":"ok","service":"atlas-earth-os","version":"3.7.0",
#  "network":"mainnet","layers":31,"phases":19,...}

# 2. Create a proof
curl -X POST https://<your-domain>/api/proof.py \
  -H 'Content-Type: application/json' \
  -d '{"creator_id":"did:atlas:alice","category":"CREATED_KNOWLEDGE","tier":"medium","hours":8}'

# Expected
# {"proof_id":"<uuid>","base_value":"230.0000","can_mint":false,
#  "attestations_required":2,...}

# 3. Mint against that proof
curl -X POST https://<your-domain>/api/mint.py \
  -H 'Content-Type: application/json' \
  -d '{"proof_id":"<uuid>","base_value":230,"confidence":0.9}'

# Expected
# {"minted":"207.0000","halvings_elapsed":0,"next_halving_in_days":...,
#  "genesis_supply_cap":"1000000000",...}
```

---

## Custom domain

Vercel dashboard → **Settings → Domains** → add your domain → point DNS at
`cname.vercel-dns.com`. TLS is provisioned automatically.

---

## Environment variables (optional)

| Variable | Purpose | Default |
|----------|---------|---------|
| `ATLAS_NETWORK` | Badge network label | `mainnet` |
| `ATLAS_VERSION` | Version string in health output | `3.7.0` |

Set them in the Vercel dashboard under **Settings → Environment Variables**.

---

## Limits to be aware of

| Limit | Vercel Hobby | Vercel Pro |
|-------|--------------|------------|
| Function duration | 10s | 60s (configurable) |
| Memory | 1 GB | 3 GB |
| Cold start | ~300ms (stdlib only) | ~300ms |
| Bandwidth | 100 GB/mo | 1 TB/mo |

The demo endpoints fit comfortably inside Hobby limits. If you later want the full
engine (validators, AMM, mesh) online, deploy `src/` as a long-running service on
Fly.io, Railway, Render, or Kubernetes — those support persistent state and
background processes that serverless cannot.

---

## What the Vercel surface deliberately omits

Serverless is stateless and short-lived. These need a persistent host:

- Validator node operation and epoch progression
- Proof attestation persistence (the demo returns `can_mint: false`)
- AMM pools and bonding curve state
- Mesh networking and thought-packet routing
- Autonomous operations (self-healing, chaos experiments, runbooks)

See `deploy/kubernetes/` and `deploy/helm/` for the full-engine path.

**Forged by TITAN FORGE** 🔥
