// Run in YOUR OWN browser console on a TSY live-departures page, e.g.
// https://journeyplanner.travelsouthyorkshire.com/?stoptype=tram_stop&fromcode=9400ZZSYCAT2
// It records the page's own departures response once (no polling), strips every `id` key in the
// browser (those can hold third-party API credentials), and downloads {ATCO}_{UTC timestamp}.json.
(function () {
  const atco = new URLSearchParams(location.search).get("fromcode");
  if (!atco) { console.error("No fromcode in the URL; open a stop's departures page first."); return; }
  const strip = (n) => Array.isArray(n) ? n.map(strip)
    : n && typeof n === "object" ? Object.fromEntries(Object.entries(n).filter(([k]) => k !== "id").map(([k, v]) => [k, strip(v)]))
    : n;
  const send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    this.addEventListener("load", () => {
      if (!/departures\/bus/.test(this.responseURL)) return;
      XMLHttpRequest.prototype.send = send; // capture once only
      const clean = strip(JSON.parse(this.responseText));
      const ts = new Date(clean.request_time).toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([JSON.stringify(clean)], { type: "application/json" }));
      a.download = `${atco}_${ts}.json`;
      a.click();
    });
    return send.apply(this, arguments);
  };
  // The page's click handler normally initialises this counter; on a fresh page it is undefined and
  // updateModalDepartures would throw before making its request.
  window.modalDataRefreshCounter = 0;
  updateModalDepartures(atco); // the page's own function: one request, like the page's refresh
})();
