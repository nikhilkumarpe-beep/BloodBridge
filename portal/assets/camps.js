const $ = (selector) => document.querySelector(selector);
const preview = document.body.hasAttribute("data-preview");
const escapeText = (s) =>
  String(s).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const pretty = (d, opts = { day: "numeric", month: "long", year: "numeric" }) =>
  new Date(d + "T00:00Z").toLocaleDateString("en-GB", {
    ...opts,
    timeZone: "UTC",
  });
const key = "np.camp.practice.1";
let state,
  selected = location.hash.slice(1),
  organiser = true,
  busy = false;
const active = () => state.camps.find((c) => c.id === selected);
function notice(msg = "", error = false) {
  $("#status").textContent = msg;
  $("#status").classList.toggle("bad", error);
}
function sample() {
  const today = new Date(Date.now() + 19800000).toISOString().slice(0, 10);
  const cached = JSON.parse(localStorage.getItem(key) || "null");
  if (cached?.today === today) return cached;
  return {
    today,
    current: "08:00",
    areas: [
      "Jayanagar",
      "Indiranagar",
      "Whitefield",
      "Hebbal",
      "Koramangala",
      "Rajajinagar",
    ],
    signed: true,
    staff: true,
    camps: [
      {
        id: "park",
        name: "Tech Park blood drive",
        area: "Whitefield",
        day: today,
        capacity: 15,
        counts: {
          "09:00": [14, 12],
          "10:00": [11, 8],
          "11:00": [8, 3],
          "12:00": [6, 0],
        },
        ticket: null,
      },
      {
        id: "college",
        name: "Campus volunteer day",
        area: "Jayanagar",
        day: today,
        capacity: 10,
        counts: {
          "09:00": [10, 7],
          "10:00": [6, 4],
          "11:00": [4, 1],
          "12:00": [3, 0],
        },
        ticket: null,
      },
    ],
  };
}
function demoChange(action, d) {
  const c = active();
  if (action === "create") {
    const id = crypto.randomUUID();
    state.camps.unshift({
      id,
      ...d,
      capacity: Number(d.capacity),
      counts: {
        "09:00": [0, 0],
        "10:00": [0, 0],
        "11:00": [0, 0],
        "12:00": [0, 0],
      },
      ticket: null,
    });
    selected = id;
  } else if (c && !c.closed) {
    if (action === "book" && !c.ticket && c.counts[d.slot][0] < c.capacity) {
      c.ticket = {
        slot: d.slot,
        code: crypto
          .randomUUID()
          .replaceAll("-", "")
          .slice(0, 10)
          .toUpperCase(),
        state: "Booked",
      };
      c.counts[d.slot][0]++;
    }
    if (action === "move") {
      const t = c.ticket;
      if (!t || t.state !== "Booked" || t.code !== d.code ||
          t.slot !== d.original || t.slot === d.slot ||
          !c.counts[d.slot] || c.counts[d.slot][0] >= c.capacity ||
          [d.slot, t.slot].some(s => c.day < state.today ||
            (c.day === state.today && s <= state.current))) {
        throw Error("Time unavailable. Refresh your visit.");
      }
      c.counts[t.slot][0]--;
      c.counts[d.slot][0]++;
      t.slot = d.slot;
    }
    if (action === "cancel" && c.ticket?.state === "Booked") {
      c.counts[c.ticket.slot][0]--;
      c.ticket = null;
    }
    if (action === "arrive") {
      if (
        !c.ticket ||
        c.ticket.state !== "Booked" ||
        c.ticket.code !== d.code.trim().toUpperCase()
      )
        throw Error(
          "Use a ticket you booked in Donor view. A code works once.",
        );
      c.ticket.state = "Arrived";
      c.counts[c.ticket.slot][1]++;
    }
    if (action === "close") c.closed = true;
  }
  localStorage.setItem(key, JSON.stringify(state));
}
async function load() {
  const r = preview ? null : await fetch("/api/camps", { cache: "no-store" });
  if (r && !r.ok)
    throw Error("Unable to refresh. Reload to check the latest status.");
  state = preview ? sample() : await r.json();
  if (!active()) selected = state.camps[0]?.id || "";
  if (!state.staff) organiser = false;
  draw();
}
async function change(action, d = {}) {
  if (busy) return;
  busy = true;
  try {
    if (preview) demoChange(action, d);
    else {
      const response = await fetch("/api/camps", {
        method: "POST",
        body: new URLSearchParams({
          ...d,
          action,
          id: selected,
          csrf: state.csrf,
        }),
      });
      if (!response.ok) {
        const message = new DOMParser()
          .parseFromString(await response.text(), "text/html")
          .querySelector("p")?.textContent;
        await load();
        throw Error(message || "Could not save. Refresh and try again.");
      }
      selected = (await response.json()).id;
    }
    $("#new").close();
    await load();
    notice(
      {
        book: "Visit booked. Bring your check-in code.",
        move: "Time updated. Your check-in code is unchanged.",
        cancel: "Visit cancelled.",
        create: "Camp created.",
        arrive: "Check-in recorded.",
        close: "Camp closed.",
      }[action],
    );
  } catch (e) {
    if ($("#new").open) $("#error").textContent = e.message;
    else notice(e.message, true);
  } finally {
    busy = false;
  }
}
function report(c) {
  const rows = [
    "Date,Arrival IST,Seats,Registrations,Checked in,Not checked in",
    ...Object.entries(c.counts).map(([slot, [booked, arrived]]) =>
      [c.day, slot, c.capacity, booked, arrived, booked - arrived].join(","),
    ),
  ];
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([rows.join("\r\n")], { type: "text/csv" }),
  );
  a.download = "NammaPulse-" + c.day + "-" + c.id + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}
function draw() {
  const c = active();
  $("#switch").hidden = !state.staff;
  $("#switch").textContent = organiser ? "Donor view" : "Organiser view";
  $("#create").hidden = !organiser;
  $("#subtitle").textContent = preview
    ? "Sample data · Book in Donor view, then enter the ticket in Organiser view. Resets daily."
    : organiser
      ? "Manage arrivals and download attendance reports."
      : "Choose a camp and reserve an arrival time.";
  $("#events").innerHTML = state.camps
    .map(
      (e) =>
        '<button class="event" aria-pressed="' +
        (e.id === selected) +
        '" data-id="' +
        e.id +
        '"><time><b>' +
        e.day.slice(-2) +
        "</b>" +
        pretty(e.day, { month: "short" }) +
        "</time><span>" +
        escapeText(e.name) +
        "<small>" +
        escapeText(e.area) +
        (e.closed ? " · Closed" : "") +
        "</small></span></button>",
    )
    .join("");
  const detail = $("#detail");
  if (!c) {
    detail.textContent = organiser
      ? "Create a camp to open registration."
      : "No camps are scheduled yet.";
    return;
  }
  const stats = Object.values(c.counts),
    registered = stats.reduce((s, x) => s + x[0], 0),
    arrived = stats.reduce((s, x) => s + x[1], 0);
  const cap = c.capacity * stats.length;
  const t = c.ticket;
  const upcoming = (s) =>
    c.day > state.today || (c.day === state.today && s > state.current);
  const open = !c.closed && Object.keys(c.counts).some(upcoming);
  const metric = (label, n) =>
    "<div><small>" + label + "</small><b>" + n + "</b></div>";
  let html =
    '<div class="title"><div><div class="kicker">' +
    (c.closed ? "CLOSED" : open ? "REGISTRATION OPEN" : "REGISTRATION ENDED") +
    "</div><h2>" +
    escapeText(c.name) +
    "</h2><p>" +
    escapeText(c.area) +
    " · " +
    pretty(c.day) +
    " · IST</p></div>" +
    (organiser
      ? '<button id="export" class="outline">Export CSV ↓</button>'
      : "") +
    "</div>";
  if (organiser)
    html +=
      '<div class="metric">' +
      metric("Registered", registered + " / " + cap) +
      metric("Checked in", arrived) +
      metric(
        "Attendance",
        registered ? Math.round((arrived / registered) * 100) + "%" : "—",
      ) +
      "</div>";
  if (!organiser && t)
    html +=
      '<div class="ticket">' +
      (c.closed ? "Camp closed" : t.state) +
      " · " +
      t.slot +
      " IST<br><b>" +
      escapeText(t.code) +
      "</b>" +
      (t.state === "Booked" && !c.closed && upcoming(t.slot)
        ? '<div class="row"><button id="cancel" class="outline">Cancel visit</button></div>'
        : "") +
      "</div>";
  html += "<h3>Arrival times</h3>";
  for (const [slot, [n, inRoom]] of Object.entries(c.counts)) {
    const free = c.capacity - n;
    html +=
      '<div class="slot"><b>' +
      slot +
      '</b><div><progress aria-label="Seats reserved at ' +
      slot +
      '" value="' +
      n +
      '" max="' +
      c.capacity +
      '"></progress><p class="minor">' +
      n +
      " of " +
      c.capacity +
      " reserved</p></div>";
    html += organiser
      ? "<span>" + inRoom + " arrived</span>"
      : !c.closed && upcoming(slot) && free && !t && state.signed
        ? '<button data-slot="' + slot + '">Book</button>'
        : !c.closed && free && t?.state === "Booked" && t.slot !== slot &&
            upcoming(slot) && upcoming(t.slot)
          ? '<button data-move="' + slot + '">Move to ' + slot + '</button>'
        : "<span>" +
          (t?.slot === slot
            ? "Your time"
            : !upcoming(slot) || c.closed
              ? "Closed"
              : free
                ? free + " left"
                : "Full") +
          "</span>";
    html += "</div>";
  }
  if (!state.signed)
    html +=
      '<p><a href="/?camp=' +
      c.id +
      '">Sign in or register to book this camp →</a></p>';
  if (organiser) {
    if (!c.closed && c.day === state.today)
      html +=
        '<form id="checkin"><label>Check-in code<div class="row"><input aria-label="Ticket code" name="code" autocomplete="off" placeholder="10-character ticket" maxlength="10" required><button>Check in</button></div></label></form>';
    html +=
      '<p class="minor">Reports contain hourly totals only. Attendance counts people who checked in, not units collected.</p><div class="row">' +
      (!preview
        ? '<button class="outline" id="copy">Copy camp link</button>'
        : "") +
      (!c.closed && c.day <= state.today
        ? '<button class="plain" id="end">Close camp</button>'
        : "") +
      "</div>";
  }
  detail.innerHTML = html;
  if ($("#export"))
    $("#export").onclick = async () => {
      try {
        const id = c.id;
        if (!preview) await load();
        if (!state.staff || active()?.id !== id)
          throw Error("Reopen this camp to export.");
        report(active());
      } catch (e) {
        notice(e.message, true);
      }
    };
  if ($("#copy"))
    $("#copy").onclick = async () => {
      const url = location.origin + location.pathname + "#" + c.id;
      try {
        await navigator.clipboard.writeText(url);
        notice("Camp link copied.");
      } catch {
        notice(url);
      }
    };
  for (const button of document.querySelectorAll("#detail [data-move]")) {
    button.onclick = () => {
      const slot = button.dataset.move;
      if (confirm("Move your visit from " + t.slot + " to " + slot + "? Your code stays the same.")) {
        change("move", { slot, code: t.code, original: t.slot });
      }
    };
  }
  if ($("#cancel"))
    $("#cancel").onclick = () => change("cancel", { code: t.code });
  if ($("#end"))
    $("#end").onclick = () => {
      if (confirm("Close this camp permanently and stop check-ins?"))
        change("close");
    };
  if ($("#checkin"))
    $("#checkin").onsubmit = (e) => {
      e.preventDefault();
      change("arrive", { code: e.target.elements.code.value });
    };
}
$("#switch").onclick = () => {
  organiser = !organiser;
  notice();
  draw();
};
$("#events").onclick = (e) => {
  const b = e.target.closest("[data-id]");
  if (b && !busy) {
    selected = b.dataset.id;
    history.replaceState(null, "", "#" + selected);
    notice();
    draw();
  }
};
$("#detail").onclick = (e) => {
  if (e.target.dataset.slot) change("book", { slot: e.target.dataset.slot });
};
$("#create").onclick = () => {
  $("#plan").reset();
  $("#error").textContent = "";
  $("#day").min = state.today;
  $("#day").max = new Date(Date.parse(state.today) + 180 * 86400000)
    .toISOString()
    .slice(0, 10);
  $("#district").replaceChildren(...state.areas.map((a) => new Option(a, a)));
  $("#new").showModal();
};
$(".x").onclick = () => $("#new").close();
$("#plan").onsubmit = (e) => {
  e.preventDefault();
  change("create", Object.fromEntries(new FormData(e.target)));
};
load().catch((e) => notice(e.message, true));
