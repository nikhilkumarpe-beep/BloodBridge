// Shared between the browser walkthrough and the server-rendered dashboard.
(() => {
  const one = (s) => document.querySelector(s);
  const many = (s) => [...document.querySelectorAll(s)];
  const board = one("#board");
  const areas = one("#areas");
  if (!board) {
    areas?.remove();
    return;
  }
  const area = one("#area"),
    group = one("#group"),
    grid = one(".grid");
  const key = "nammaPulse.areas";
  let saved = new Set(),
    layout = "cards",
    filter = "";
  try {
    saved = new Set(JSON.parse(localStorage.getItem(key) || "[]"));
    layout =
      localStorage.getItem("nammaPulse.layout") === "list" ? "list" : "cards";
  } catch {}
  const cards = () => many(".grid article");
  function chooseLayout(value) {
    layout = value;
    grid.classList.toggle("compact", value === "list");
    many("[data-layout]").forEach((b) =>
      b.setAttribute("aria-pressed", b.dataset.layout === value),
    );
    try {
      localStorage.setItem("nammaPulse.layout", value);
    } catch {}
  }
  many("[data-layout]").forEach(
    (b) => (b.onclick = () => chooseLayout(b.dataset.layout)),
  );
  chooseLayout(layout);
  function refresh() {
    let count = 0;
    for (const card of cards()) {
      const data = card.dataset;
      let mark = card.querySelector(".mark");
      if (!mark) {
        mark = document.createElement("button");
        mark.className = "mark";
        mark.innerHTML =
          '<svg aria-hidden="true" class="icon" viewBox="0 0 24 24"><path d="M6 3H18V21L12 17L6 21Z"/></svg>';
        mark.onclick = () => {
          if (saved.has(data.area)) saved.delete(data.area);
          else saved.add(data.area);
          try {
            localStorage.setItem(key, JSON.stringify([...saved]));
          } catch {}
          refresh();
        };
        card.querySelector(".between").append(mark);
      }
      const active = saved.has(data.area);
      data.saved = active ? "1" : "0";
      mark.setAttribute("aria-pressed", active);
      mark.title = (active ? "Unsave " : "Save ") + data.area;
      mark.setAttribute("aria-label", mark.title);
      card.hidden = !!(
        (area.value && area.value !== data.area) ||
        (group.value && group.value !== data.blood) ||
        (filter && data[filter] !== "1")
      );
      if (!card.hidden) count++;
    }
    one("#count").textContent = count;
    one("#empty").hidden = count > 0;
    one("#empty h3").textContent =
      filter === "saved" && !saved.size
        ? "Bookmark a neighbourhood on a request to see it here."
        : cards().length
          ? "No matching requests"
          : "No open requests right now";
    one("#reset").hidden = !cards().length;
    many("[data-filter]").forEach((b) =>
      b.setAttribute("aria-pressed", filter === b.dataset.filter),
    );
  }
  area.onchange = group.onchange = refresh;
  many("[data-filter]").forEach(
    (b) =>
      (b.onclick = () => {
        filter = b.dataset.filter;
        refresh();
      }),
  );
  one("#reset").onclick = () => {
    filter = group.value = area.value = "";
    refresh();
  };
  areas.onclick = () => {
    const districts = one("#districts");
    districts.replaceChildren();
    for (const option of area.options) {
      if (!option.value) continue;
      const matches = cards().filter((c) => c.dataset.area === option.value);
      const button = document.createElement("button");
      button.textContent = option.value;
      const info = document.createElement("span");
      info.textContent =
        matches.length +
        " open" +
        (matches.length
          ? "  ·  " +
            [...new Set(matches.map((c) => c.dataset.blood))].join(", ")
          : "");
      button.append(info);
      button.onclick = () => {
        one("#explore").close();
        filter = group.value = "";
        area.value = option.value;
        refresh();
        board.scrollIntoView();
      };
      districts.append(button);
    }
    one("#explore").showModal();
  };
  refresh();
  // Keep the original select responsible for form submission.
  const picker = one("#booking select");
  if (picker) {
    const label = picker.closest("label"),
      dateList = document.createElement("div"),
      times = document.createElement("div");
    dateList.className = "days";
    times.className = "times";
    label.before(dateList, times);
    const render = () => {
      const options = [...picker.options].filter((o) => !o.disabled);
      if (!options.length) {
        times.replaceChildren();
        dateList.replaceChildren();
        label.hidden = true;
        return;
      }
      const chosen = picker.value.slice(0, 10);
      const days = [...new Set(options.map((o) => o.value.slice(0, 10)))];
      function choice(name, selected, click) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = name;
        b.setAttribute("aria-pressed", selected);
        b.onclick = click;
        return b;
      }
      dateList.replaceChildren(
        ...days.map((d) =>
          choice(
            new Date(d + "T00:00Z").toLocaleDateString("en-GB", {
              weekday: "short",
              day: "numeric",
              month: "short",
              timeZone: "UTC",
            }),
            chosen === d,
            () => {
              picker.value = options.find((o) => o.value.startsWith(d)).value;
              render();
              dateList.children[days.indexOf(d)].focus();
            },
          ),
        ),
      );
      const slots = options.filter((o) => o.value.startsWith(chosen));
      times.replaceChildren(
        ...slots.map((o, i) =>
          choice(o.value.slice(11), o.selected, () => {
            picker.value = o.value;
            render();
            times.children[i].focus();
          }),
        ),
      );
      label.hidden = true;
    };
    const modal = one("#booking");
    new MutationObserver(() => {
      if (modal.open) render();
    }).observe(modal, { attributes: true, attributeFilter: ["open"] });
    if (modal.open) render();
  }
})();
