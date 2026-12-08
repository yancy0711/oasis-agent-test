# OASIS Agent

OASIS is a GIS decision-support tool for planning access to candidate cooling facilities and finding nearby places.

- **Planning.** Confirm a study boundary, set a facility budget and travel-time threshold, and compare coverage and equity on interactive maps and reports. Supported data include US Census tracts, Hong Kong census units, and mainland Chinese administrative polygons.
- **Your own data.** Select a GeoJSON or Shapefile ZIP with **Use my own data**, or drop it on the map. Review the polygons and population fields, confirm the upload, then configure and run the task in **Setup**. Candidate facilities can also be uploaded as CSV.
- **Nearby places.** Search from an address or map point and get walking, cycling, or driving directions. Listings are candidate locations. Check opening hours and access before visiting.

## Run with Docker

Create `.env` from `.env.example` if needed. Configure the data and model services you use.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build -d --wait
```

Open [the web workspace](http://127.0.0.1:5173/).

## Run for local development

Use Python 3.11 and Node.js 24. Install dependencies from the repository root.

```powershell
python -m pip install -r requirements.txt
npm --prefix frontend ci
```

Start the backend and frontend in separate terminals.

```powershell
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
npm --prefix frontend run dev
```

The CLI is available through `python -m cli.main --help`. Web run outputs are saved under `outputs_run/api_runs/`.

## Documentation

- [Regional data, uploads, and example prompts](docs/regional-data.md)
- [Deployment and configuration](DEPLOYMENT.md)
