function relativeAge(value) {
  if (!value) return "Recently";
  const elapsed = Math.max(0, Date.now() - new Date(value).getTime());
  const minutes = Math.floor(elapsed / 60000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} hr ago`;
  return `${Math.floor(hours / 24)} day(s) ago`;
}

export function adaptReport(report, index = 0) {
  if (!report) return null;
  const id = report.report_id || report.id;
  const latitude = report.latitude ?? report.lat;
  const longitude = report.longitude ?? report.lng;
  const description = report.description || "";
  const risk = report.risk_level ?? report.risk ?? null;
  const status = report.status || "processing";
  const animalType = report.animal_type || report.animal || "unknown";
  const createdAt = report.created_at;
  const title = report.title || description.split(/[.!?]/)[0].slice(0, 72) || "Animal welfare report";
  const place = report.place || (Number.isFinite(latitude) && Number.isFinite(longitude)
    ? `${latitude.toFixed(4)}, ${longitude.toFixed(4)}`
    : "Location unavailable");

  return {
    ...report,
    id,
    report_id: id,
    title,
    description,
    animal: String(animalType).replaceAll("_", " "),
    animal_type: animalType,
    lat: latitude,
    lng: longitude,
    latitude,
    longitude,
    place,
    risk,
    status,
    age: report.age || relativeAge(createdAt),
    weather: report.weather
      ? `${report.weather.temperature_c ?? "—"}°C · ${report.weather.condition}`
      : "Not available",
    image: report.image_url || report.image || null,
  };
}

export function adaptReports(payload) {
  const items = Array.isArray(payload) ? payload : payload?.items || [];
  return items.map((item, index) => adaptReport(item, index));
}
