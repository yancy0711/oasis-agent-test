import { useEffect, useImperativeHandle, useRef, useState, type Ref } from "react";
import type { FeatureCollection, Polygon, MultiPolygon } from "geojson";
import { previewDemandGeometry, readDemandShapefile, uploadDemand } from "../../api/client";
import type { DemandUpload } from "../../api/models";
import { useWorkspacePreferences } from "../../app/WorkspacePreferences";
import { useAppStore } from "../../store/appStore";

const fieldAliases = {
  id: ["zone_id", "unit_id", "geoid", "stpug", "id", "分區編號", "分区编号"],
  population: ["total_population", "population", "t_pop", "總人口", "总人口"],
  older: ["age65", "pop_65plus", "elderly_population", "age_5", "65歲及以上人口", "65岁及以上人口"],
};

export const demandFileAccept = ".geojson,.json,.zip,.shp,.shx,.dbf,.prj,.cpg";
export type DemandUploadHandle = { openFiles: (files: File[]) => void };

export function RegionalDataUpload({ place, active, onPreview, onConfirm, onRemove, ref }: {
  place?: string;
  active?: DemandUpload | null;
  onPreview: (geometry: FeatureCollection | null) => void;
  onConfirm: (data: DemandUpload) => void;
  onRemove?: () => void;
  ref?: Ref<DemandUploadHandle>;
}) {
  const { t } = useWorkspacePreferences();
  const [file, setFile] = useState<File>();
  const [geometry, setGeometry] = useState<FeatureCollection>();
  const [previewError, setPreviewError] = useState("");
  const [filename, setFilename] = useState("");
  const [reading, setReading] = useState(false);
  const [columns, setColumns] = useState<string[]>([]);
  const [placeOverride, setPlaceOverride] = useState<string>();
  const [epsg, setEpsg] = useState("4326");
  const [coordinateSystem, setCoordinateSystem] = useState<"epsg" | "gcj02">("epsg");
  const [year, setYear] = useState("");
  const [fields, setFields] = useState({ id: "", population: "", older: "" });
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const readToken = useRef(0);
  const disclosure = useRef<HTMLDetailsElement>(null);
  const name = placeOverride ?? place ?? "";

  useEffect(() => {
    setPreviewError("");
    if (!file || !geometry || (coordinateSystem === "epsg" && !epsg)) {
      onPreview(null);
      return;
    }
    if (coordinateSystem === "epsg" && epsg === "4326") {
      onPreview(geometry);
      return;
    }
    onPreview(null);
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void previewDemandGeometry(file, coordinateSystem, epsg, controller.signal).then((result) => {
        if (!controller.signal.aborted) onPreview(result);
      }).catch((reason: Error) => {
        if (!controller.signal.aborted) setPreviewError(reason.message);
      });
    }, 300);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [file, geometry, coordinateSystem, epsg, onPreview]);

  async function chooseFiles(files: File[]) {
    if (pending || !files.length) return;
    const token = ++readToken.current;
    const next = files[0];
    setFile(undefined);
    onPreview(null);
    setColumns([]);
    setError("");
    setReading(true);
    try {
      if (files.reduce((sum, part) => sum + part.size, 0) > 20 * 1024 * 1024) throw new Error(t("Demand files must total 20 MiB or less."));
      const isGeoJSON = files.length === 1 && /\.(geojson|json)$/i.test(next.name);
      const converted = isGeoJSON ? null : await readDemandShapefile(files);
      const source = (converted?.geometry ?? JSON.parse((await next.text()).replace(/^\uFEFF/, ""))) as FeatureCollection<Polygon | MultiPolygon> & {
        crs?: { properties?: { name?: string } };
        metadata?: { place?: string; population_year?: number };
      };
      if (token !== readToken.current) return;
      if (source.type !== "FeatureCollection" || !Array.isArray(source.features) || !source.features.length
        || source.features.some((feature) => !["Polygon", "MultiPolygon"].includes(feature?.geometry?.type))) {
        throw new Error(t("Choose a GeoJSON FeatureCollection of demand polygons."));
      }
      const names = Array.from(new Set(source.features.flatMap((feature) => Object.keys(feature?.properties ?? {}))));
      const guess = (aliases: string[]) => names.find((column) => aliases.includes(column.toLowerCase())) ?? "";
      setFields({ id: guess(fieldAliases.id), population: guess(fieldAliases.population), older: guess(fieldAliases.older) });
      const declaredCrs = source.crs?.properties?.name ?? "";
      const gcj = /gcj[- ]?02/i.test(declaredCrs);
      const inputEpsg = converted ? (converted.epsg?.toString() ?? "") : declaredCrs.match(/EPSG[\s:/]*(\d+)$/i)?.[1] ?? "4326";
      setCoordinateSystem(gcj ? "gcj02" : "epsg");
      setEpsg(inputEpsg);
      setColumns(names);
      setPlaceOverride(typeof source.metadata?.place === "string" && source.metadata.place.trim()
        ? source.metadata.place : place || next.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " ").slice(0, 250));
      setYear(typeof source.metadata?.population_year === "number" ? String(source.metadata.population_year) : "");
      setFilename(next.name);
      setGeometry(source);
      setFile(isGeoJSON ? next : new File([JSON.stringify(source)], next.name.replace(/\.[^.]+$/, ".geojson"),
        { type: "application/geo+json" }));
    } catch (reason) {
      if (token === readToken.current) setError(reason instanceof Error ? reason.message : "Could not read demand polygons.");
    } finally {
      if (token === readToken.current) setReading(false);
    }
  }

  useImperativeHandle(ref, () => ({
    openFiles(files) {
      if (disclosure.current) disclosure.current.open = true;
      void chooseFiles(files);
    },
  }));

  async function submit() {
    if (!file || !fields.id || !fields.population || !name.trim() || pending) return;
    const form = new FormData();
    form.set("file", file);
    form.set("place_name", name.trim());
    form.set("id_field", fields.id);
    form.set("population_field", fields.population);
    form.set("older_field", fields.older);
    form.set("coordinate_system", coordinateSystem);
    if (coordinateSystem === "epsg") form.set("epsg", epsg);
    if (year) form.set("year", year);
    setError("");
    setPending(true);
    const taskVersion = useAppStore.getState().taskVersion;
    try {
      const data = await uploadDemand(form);
      if (useAppStore.getState().taskVersion === taskVersion) onConfirm(data);
      setFile(undefined);
      onPreview(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not upload demand data.");
    } finally {
      setPending(false);
    }
  }

  return <details className="workbench-disclosure" ref={disclosure}>
    <summary>{t("Demand polygons and population")}</summary>
    <p>{t("Choose a GeoJSON, a Shapefile ZIP, or matching .shp, .shx and .dbf files. Include .prj for projected data.")}</p>
    <label className="field"><span>{t("Demand GeoJSON or Shapefile")}</span><input type="file" multiple accept={demandFileAccept} disabled={pending}
      onChange={(event) => { void chooseFiles(Array.from(event.currentTarget.files ?? [])); event.currentTarget.value = ""; }} /></label>
    {reading && <p role="status">{t("Reading demand polygons…")}</p>}
    {file && <fieldset className="regional-field-mapping" disabled={pending}>
      <legend>{t("Confirm field mapping")}</legend>
      <p>{filename}</p>
      {!fields.population && <p>{t("Select a population count field to use these polygons as demand.")}</p>}
      <label className="field"><span>{t("Study area")}</span><input value={name} onChange={(event) => setPlaceOverride(event.target.value)} maxLength={250} /></label>
      <label className="field"><span>{t("Demand coordinates")}</span>
        <select value={coordinateSystem} onChange={(event) => setCoordinateSystem(event.target.value === "gcj02" ? "gcj02" : "epsg")}>
          <option value="epsg">{t("EPSG coordinate system")}</option>
          <option value="gcj02">{t("GCJ-02 (mainland China, approximate conversion)")}</option>
        </select>
      </label>
      {coordinateSystem === "epsg" && <label className="field"><span>{t("Input EPSG code")}</span><input type="number" min={1} value={epsg} onChange={(event) => setEpsg(event.target.value)} /></label>}
      <label className="field"><span>{t("Data year (optional)")}</span><input type="number" min={1900} max={2100} value={year} onChange={(event) => setYear(event.target.value)} /></label>
      {([["id", "Zone ID"], ["population", "Total population"], ["older", "Age 65+ population (optional)"]] as const).map(([key, label]) =>
        <label className="field" key={key}><span>{t(label)}</span><select aria-label={t(label)} value={fields[key]} onChange={(event) => setFields({ ...fields, [key]: event.target.value })}>
          <option value="">{t(key === "older" ? "Unavailable" : "Choose a field")}</option>
          {columns.map((column) => <option value={column} key={column}>{column}</option>)}
        </select></label>
      )}
      <button type="button" disabled={pending || !fields.id || !fields.population || !name.trim() || (coordinateSystem === "epsg" && !epsg)} onClick={() => void submit()}>
        {t(pending ? "Validating upload" : "Confirm data and open Setup")}
      </button>
      <button type="button" className="button--secondary" onClick={() => { setFile(undefined); setError(""); onPreview(null); }}>{t("Cancel")}</button>
    </fieldset>}
    {active && <div className="upload-status workbench-confirmed">
      <span role="status">{active.filename} · {active.units} {t("demand zones")}{active.year ? ` · ${active.year}` : ""}</span>
      {onRemove && <button type="button" className="upload-remove" title={t("Remove uploaded demand polygons")}
        aria-label={t("Remove uploaded demand polygons")} disabled={pending} onClick={onRemove}>×</button>}
    </div>}
    {error && <p className="error" role="alert">{error}</p>}
    {previewError && <p className="error" role="alert">{previewError}</p>}
  </details>;
}
