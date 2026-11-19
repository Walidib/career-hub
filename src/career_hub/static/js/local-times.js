// Shows booking times in the visitor's own time zone.
//
// The server writes every time in London time inside a <time> element whose
// datetime attribute holds the exact moment, for example
// <time datetime="2031-07-01T09:00:00+00:00" data-local="time">10:00</time>.
// For a visitor outside the UK, this rewrites the text in their time zone.
// Without JavaScript, the page still works and shows London time.
"use strict";

(function () {
  // The browser's time zone, such as "Europe/Paris" or "America/New_York".
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (!zone || zone === "Europe/London") {
    return; // London times are already right.
  }

  const formats = {
    time: { hour: "2-digit", minute: "2-digit" },
    datetime: {
      weekday: "long",
      day: "numeric",
      month: "long",
      hour: "2-digit",
      minute: "2-digit",
    },
  };

  document.querySelectorAll("time[data-local]").forEach((element) => {
    const options = formats[element.dataset.local];
    if (!options) {
      return;
    }
    const moment = new Date(element.getAttribute("datetime"));
    // undefined: use the visitor's own language settings for the format.
    element.textContent = new Intl.DateTimeFormat(undefined, options).format(moment);
  });

  document.querySelectorAll("[data-timezone-note]").forEach((element) => {
    element.textContent = `Times are shown in your time zone (${zone}). Days follow London dates.`;
  });
})();
