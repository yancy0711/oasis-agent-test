import createClient from "openapi-fetch";
import type { Feature } from "geojson";
import type { paths } from "./generated";
import { apiError } from "./errors";
import type {
  ParseResponse,
  DataSourceStatus,
  DemandUpload,
  OfficialResources,
  RegionalCensus,
  PlaceConfirmResponse,
  PlaceResolveResponse,
  RouteOriginCandidate,
  RoutingMode,
  RunAccepted,
  RunRevisionRequest,
  RunSnapshot,
  StudyInputLayers,
  TaskSpec,
  UiConfigResponse,
  UploadResponse,
} from "./models";

const client = createClient<paths>({ baseUrl: "/api" });

async function readErrorBody(response: Response): Promise<unknown> {
  const text = await response.text();
  try { return JSON.parse(text); } catch {
    return { detail: `Request failed (HTTP ${response.status}). ${text.trim().startsWith("<") ? "The server returned a non-JSON error. Please retry." : text.slice(0, 300)}` };
  }
}

function valueOrThrow<T>(data: T | undefined, error: unknown, fallback: string): T {
  if (error || data === undefined) throw apiError(error, fallback);
  return data;
}

export async function getConfig(): Promise<UiConfigResponse> {
  const { data, error } = await client.GET("/v1/config", { signal: AbortSignal.timeout(10_000) });
  return valueOrThrow(data, error, "Could not load application configuration.");
}

export async function getDataSourceStatus(): Promise<DataSourceStatus> {
  const { data, error } = await client.GET("/v1/data-sources/status");
  return valueOrThrow(data, error, "Could not check approved data sources.");
}

export async function getOfficialResources(placeName: string): Promise<OfficialResources> {
  const { data, error } = await client.GET("/v1/official-resources", { params: { query: { place_name: placeName } } });
  return valueOrThrow(data, error, "Could not check official cooling resources.");
}

export async function getRegionalCensus(place: string, signal: AbortSignal): Promise<RegionalCensus> {
  const response = await fetch(`/api/v1/regional-data?place_name=${encodeURIComponent(place)}`, { signal });
  if (!response.ok) throw apiError(await readErrorBody(response), "Could not check regional census data.");
  return response.json() as Promise<RegionalCensus>;
}

export async function getStudyBoundary(place: string, signal: AbortSignal): Promise<import("geojson").FeatureCollection> {
  const response = await fetch(`/api/v1/regional-data/download?layer=boundary&place_name=${encodeURIComponent(place)}`, { signal });
  if (!response.ok) throw apiError(await readErrorBody(response), "Could not load the study boundary.");
  return response.json();
}

export async function getStudyInputLayers(runId: string, signal: AbortSignal): Promise<StudyInputLayers> {
  const response = await fetch(`/api/v1/runs/${encodeURIComponent(runId)}/input-layers`, { signal });
  if (!response.ok) return {};
  return response.json();
}

export async function uploadDemand(form: FormData): Promise<DemandUpload> {
  const response = await fetch("/api/v1/uploads/demand", { method: "POST", body: form });
  if (!response.ok) throw apiError(await readErrorBody(response), "Could not upload demand data.");
  return response.json() as Promise<DemandUpload>;
}

export async function previewDemandGeometry(file: File, crs: string, epsg: string, signal: AbortSignal): Promise<GeoJSON.FeatureCollection> {
  const form = new FormData();
  form.set("file", file);
  form.set("coordinate_system", crs);
  if (crs === "epsg") form.set("epsg", epsg);
  const response = await fetch("/api/v1/uploads/demand/preview", { method: "POST", body: form, signal });
  if (!response.ok) throw apiError(await readErrorBody(response), "Could not preview the demand polygons.");
  return response.json();
}

export async function readDemandShapefile(files: File[]): Promise<{ geometry: GeoJSON.FeatureCollection; epsg: number | null }> {
  const form = new FormData();
  for (const file of files) form.append("files", file);
  const response = await fetch("/api/v1/uploads/demand/shapefile", { method: "POST", body: form });
  if (!response.ok) throw apiError(await readErrorBody(response), "Could not read the Shapefile.");
  return response.json();
}

export interface StreetViewResult {
  available: boolean;
  status: "available" | "no_image" | "not_configured" | "error";
  provider: string;
  message: string;
  image_id?: string | null;
  image_url?: string | null;
  viewer_url?: string | null;
  captured_at?: string | number | null;
  creator?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  distance_m?: number | null;
}

export async function getStreetView(latitude: number, longitude: number, radiusM = 100): Promise<StreetViewResult> {
  const query = new URLSearchParams({
    lat: String(latitude), lon: String(longitude), radius_m: String(radiusM),
  });
  const response = await fetch(`/api/streetview?${query}`, { signal: AbortSignal.timeout(40_000) });
  if (!response.ok) throw new Error(`Street-level imagery request failed (${response.status}).`);
  return response.json() as Promise<StreetViewResult>;
}

export interface LlmConnectionInput {
  provider: "gemini" | "openai" | "openrouter" | "custom" | "local";
  base_url: string;
  model: string;
  api_key: string;
}
export interface LlmConnectionResult {
  session_id: string; provider: string; model: string; latency_ms: number;
  resolved_model: string; expires_in_seconds: number; structured_output: boolean; compatibility_attempts: number;
}

export async function testLlmConnection(input: LlmConnectionInput): Promise<LlmConnectionResult> {
  const response = await fetch("/api/v1/llm/test", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input),
  });
  if (!response.ok) {
    const detail = await readErrorBody(response);
    throw apiError(detail, "Could not connect to this model.");
  }
  return response.json() as Promise<LlmConnectionResult>;
}

export async function listLlmModels(input: Omit<LlmConnectionInput, "model">): Promise<string[]> {
  const response = await fetch("/api/v1/llm/models", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input),
  });
  if (!response.ok) {
    const detail = await readErrorBody(response);
    throw apiError(detail, "Could not read available models.");
  }
  const result = await response.json() as { models: string[] };
  return result.models;
}

export async function revokeLlmSession(sessionId: string): Promise<void> {
  await fetch(`/api/v1/llm/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE", keepalive: true,
  });
}

export async function parseTask(prompt: string, llmSessionId?: string | null, signal?: AbortSignal): Promise<ParseResponse> {
  const response = await fetch("/api/v1/parse", {
    method: "POST", signal, headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt, llm_session_id: llmSessionId ?? null }),
  });
  if (!response.ok) {
    const detail = await readErrorBody(response);
    throw apiError(detail, "Could not parse the request.");
  }
  return response.json() as Promise<ParseResponse>;
}

export async function resolvePlace(placeName: string): Promise<PlaceResolveResponse> {
  const { data, error } = await client.POST("/v1/places/resolve", {
    body: { place_name: placeName },
  });
  return valueOrThrow(data, error, "Could not resolve the study area.") as PlaceResolveResponse;
}

export async function confirmPlace(
  resolutionId: string,
  candidateId: string,
): Promise<PlaceConfirmResponse> {
  const { data, error } = await client.POST("/v1/places/confirm", {
    body: { resolution_id: resolutionId, candidate_id: candidateId },
  });
  const confirmed = valueOrThrow(data, error, "Could not confirm the study area.");
  return { ...confirmed, boundary: confirmed.boundary as PlaceConfirmResponse["boundary"] };
}

export interface CoordinateOriginResult {
  outside_us: boolean;
  message: string;
  candidates: RouteOriginCandidate[];
}

export async function reverseRouteOrigin(
  longitude: number,
  latitude: number,
): Promise<CoordinateOriginResult> {
  const response = await fetch("/api/v1/places/reverse-origin", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ longitude, latitude }),
  });
  if (!response.ok) {
    const detail = await readErrorBody(response);
    throw apiError(detail, "Could not identify the current location.");
  }
  return response.json() as Promise<CoordinateOriginResult>;
}

export async function searchRouteOrigin(query: string): Promise<CoordinateOriginResult> {
  const response = await fetch("/api/v1/places/search-origin", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query }),
  });
  if (!response.ok) {
    const detail = await readErrorBody(response);
    throw apiError(detail, "Could not search for this route origin.");
  }
  return response.json() as Promise<CoordinateOriginResult>;
}

export async function uploadCandidates(file: File, sourceCrs = "4326"): Promise<UploadResponse> {
  const form = new FormData();
  form.set("file", file);
  if (sourceCrs === "gcj02") form.set("coordinate_system", "gcj02");
  else if (sourceCrs !== "4326") form.set("epsg", sourceCrs);
  const response = await fetch("/api/v1/uploads", { method: "POST", body: form });
  if (!response.ok) {
    const detail = await readErrorBody(response);
    throw apiError(detail, "Could not upload candidate facilities.");
  }
  return response.json() as Promise<UploadResponse>;
}

export async function startRun(
  task: TaskSpec,
  mode: RoutingMode,
  candidateUploadId: string | null,
  llmSessionId?: string | null,
): Promise<RunAccepted> {
  const { data, error } = await client.POST("/v1/runs", {
    body: { task, mode, candidate_upload_id: candidateUploadId, llm_session_id: llmSessionId ?? null },
  });
  return valueOrThrow(data, error, "Could not start the run.");
}

export async function getRun(runId: string): Promise<RunSnapshot> {
  const { data, error } = await client.GET("/v1/runs/{run_id}", {
    params: { path: { run_id: runId } },
  });
  return valueOrThrow(data, error, "Could not load the run.");
}

export async function cancelRun(runId: string): Promise<RunSnapshot> {
  const { data, error } = await client.POST("/v1/runs/{run_id}/cancel", {
    params: { path: { run_id: runId } },
  });
  return valueOrThrow(data, error, "Could not cancel the run.");
}

export async function reviseRun(
  runId: string,
  body: RunRevisionRequest,
): Promise<RunAccepted> {
  const { data, error } = await client.POST("/v1/runs/{run_id}/revisions", {
    params: { path: { run_id: runId } },
    body,
  });
  return valueOrThrow(data, error, "Could not revise the run.");
}

export function artifactUrl(runId: string, name: string): string {
  return `/api/v1/runs/${encodeURIComponent(runId)}/artifacts/${encodeURIComponent(name)}`;
}

export interface PlannedRoute {
  type: "FeatureCollection";
  features: Feature[];
  summary: Record<string, unknown>;
}

export async function planPointRoute(
  runId: string, longitude: number, latitude: number, mode: "walking" | "cycling" | "driving", signal?: AbortSignal,
): Promise<PlannedRoute> {
  const response = await fetch(`/api/v1/runs/${encodeURIComponent(runId)}/routes`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ longitude, latitude, mode }),
    signal: AbortSignal.any([AbortSignal.timeout(90_000), ...(signal ? [signal] : [])]),
  });
  if (!response.ok) {
    const detail = await readErrorBody(response);
    throw apiError(detail, "Could not plan a route from this point.");
  }
  return response.json() as Promise<PlannedRoute>;
}

export async function planPlaceRoute(
  runId: string, query: string, mode: "walking" | "cycling" | "driving", signal?: AbortSignal,
): Promise<PlannedRoute> {
  const response = await fetch(
    `/api/v1/runs/${encodeURIComponent(runId)}/routes/from-place`,
    {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, mode }),
      signal: AbortSignal.any([AbortSignal.timeout(90_000), ...(signal ? [signal] : [])]),
    },
  );
  if (!response.ok) {
    const detail = await readErrorBody(response);
    throw apiError(detail, "Could not plan a route from this location.");
  }
  return response.json() as Promise<PlannedRoute>;
}

export function publicApiUrl(path: string | undefined): string | undefined {
  if (!path) return undefined;
  if (path.startsWith("/api/")) return path;
  if (path.startsWith("/v1/")) return `/api${path}`;
  return path;
}
