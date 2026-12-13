(() => {
  const mapElement = document.getElementById("map");
  if (!mapElement || typeof L === "undefined") return;

  const status = document.getElementById("searchStatus");
  const locationStatus = document.getElementById("locationStatus");
  const resultsList = document.getElementById("resultsList");
  const count = document.getElementById("resultCount");
  const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
  const map = L.map(mapElement).setView([20.5937, 78.9629], 5);
  const markers = L.layerGroup().addTo(map);
  let userLocation = null;
  let userMarker = null;
  const categoryNames = {
    hospital: "Hospital / clinic",
    police: "Police station",
    fire: "Fire station",
    ambulance: "Ambulance service",
  };
  const markerColors = { hospital: "#198754", police: "#1769aa", fire: "#e56717", ambulance: "#c62828" };
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);

  function setStatus(message, isError = false) {
    status.textContent = message;
    status.classList.toggle("text-danger", isError);
  }

  function requestLocation() {
    if (!navigator.geolocation) {
      setStatus("This browser does not support location access.", true);
      return;
    }
    setStatus("Requesting your location permission…");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        userLocation = { lat: coords.latitude, lon: coords.longitude };
        locationStatus.textContent = `${coords.latitude.toFixed(4)}, ${coords.longitude.toFixed(4)}`;
        if (userMarker) map.removeLayer(userMarker);
        userMarker = L.circleMarker([coords.latitude, coords.longitude], {
          radius: 8, color: "#fff", weight: 3, fillColor: "#1769aa", fillOpacity: 1,
        }).addTo(map).bindPopup("Your current location");
        map.setView([coords.latitude, coords.longitude], 13);
        setStatus("Location available in this page. Choose a category and search.");
      },
      (error) => {
        const messages = {
          1: "Location permission was denied. Allow it in your browser settings, or try again.",
          2: "Your location could not be determined. Check device location services and try again.",
          3: "Location request timed out. Please try again.",
        };
        setStatus(messages[error.code] || "Unable to retrieve your location.", true);
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 },
    );
  }

  function addResultCard(service) {
    const item = document.createElement("article");
    item.className = "result-item";
    const top = document.createElement("div");
    top.className = "result-item-top";
    const name = document.createElement("b");
    name.textContent = service.name;
    const category = document.createElement("span");
    category.className = "category-tag";
    category.textContent = categoryNames[service.category] || service.category;
    top.append(name, category);
    const address = document.createElement("p");
    address.textContent = service.address;
    const distance = document.createElement("span");
    distance.className = "result-meta";
    distance.textContent = `${service.distance_km.toFixed(2)} km away`;
    item.append(top, address);
    const directions = document.createElement("a");
    directions.className = "btn btn-sm btn-link px-0 ms-2";
    directions.href = `https://www.openstreetmap.org/directions?to=${encodeURIComponent(`${service.latitude},${service.longitude}`)}`;
    directions.target = "_blank";
    directions.rel = "noopener noreferrer";
    directions.textContent = "Directions";
    item.append(distance, directions);
    if (service.phone) {
      const call = document.createElement("a");
      call.className = "btn btn-sm btn-outline-primary ms-2";
      call.href = `tel:${service.phone}`;
      call.textContent = `Call ${service.phone}`;
      item.append(call);
    }
    resultsList.append(item);
  }

  function popupContent(service) {
    const popup = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = service.name;
    const line = document.createElement("div");
    line.textContent = service.address;
    const distance = document.createElement("div");
    distance.textContent = `${service.distance_km.toFixed(2)} km away`;
    popup.append(title, line, distance);
    const directions = document.createElement("a");
    directions.href = `https://www.openstreetmap.org/directions?to=${encodeURIComponent(`${service.latitude},${service.longitude}`)}`;
    directions.target = "_blank";
    directions.rel = "noopener noreferrer";
    directions.textContent = "Directions";
    popup.append(directions);
    if (service.phone) {
      const call = document.createElement("a");
      call.href = `tel:${service.phone}`;
      call.textContent = `Call ${service.phone}`;
      popup.append(call);
    }
    return popup;
  }

  async function searchNearby() {
    if (!userLocation) {
      setStatus("Set your location first. Select “Use my location” and grant permission.", true);
      return;
    }
    const button = document.getElementById("searchButton");
    button.disabled = true;
    setStatus("Searching OpenStreetMap…");
    resultsList.replaceChildren();
    markers.clearLayers();
    try {
      const query = new URLSearchParams({
        lat: userLocation.lat,
        lon: userLocation.lon,
        category: document.getElementById("category").value,
        radius: document.getElementById("radius").value,
      });
      const response = await fetch(`/api/services?${query}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Nearby search failed.");
      count.textContent = String(data.services.length);
      if (!data.services.length) {
        resultsList.textContent = "No matching services found in this radius. Map data may be incomplete.";
      } else {
        data.services.forEach((service) => {
          addResultCard(service);
          L.circleMarker([service.latitude, service.longitude], {
            radius: 8, color: "#fff", weight: 2, fillColor: markerColors[service.category] || "#1769aa", fillOpacity: 1,
          }).addTo(markers).bindPopup(popupContent(service));
        });
      }
      setStatus(`${data.services.length} result(s). ${data.completeness_note}`);
      if (markers.getLayers().length) {
        const bounds = markers.getBounds();
        if (userMarker) bounds.extend(userMarker.getLatLng());
        map.fitBounds(bounds.pad(0.18), { maxZoom: 15 });
      }
    } catch (error) {
      resultsList.textContent = error.message;
      setStatus(error.message, true);
    } finally {
      button.disabled = false;
    }
  }

  document.getElementById("locateButton").addEventListener("click", requestLocation);
  document.getElementById("searchButton").addEventListener("click", searchNearby);
  document.getElementById("sosButton").addEventListener("click", async () => {
    const confirmed = window.confirm("Record a simulated SOS event with your current location? No one will be contacted.");
    if (!confirmed) return;
    const sosStatus = document.getElementById("sosStatus");
    if (!userLocation) {
      if (!navigator.geolocation) {
        sosStatus.textContent = "This browser does not support location. No simulation was recorded.";
        return;
      }
      sosStatus.textContent = "Requesting your location permission…";
      navigator.geolocation.getCurrentPosition(
        ({ coords }) => {
          userLocation = { lat: coords.latitude, lon: coords.longitude };
          locationStatus.textContent = `${coords.latitude.toFixed(4)}, ${coords.longitude.toFixed(4)}`;
          sendSimulation(sosStatus);
        },
        () => { sosStatus.textContent = "Location permission is needed to record the simulation. Nothing was sent."; },
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 },
      );
      return;
    }
    sendSimulation(sosStatus);
  });

  async function sendSimulation(target) {
    target.textContent = "Recording simulation…";
    try {
      const response = await fetch("/api/sos", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
        body: JSON.stringify({
          latitude: userLocation.lat,
          longitude: userLocation.lon,
          contact_id: document.getElementById("sosContact").value || null,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Could not record simulation.");
      target.textContent = data.message;
    } catch (error) {
      target.textContent = error.message;
    }
  }
})();
