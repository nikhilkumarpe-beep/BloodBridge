const find = (selector) => document.querySelector(selector);
const all = (selector) => [...document.querySelectorAll(selector)];
function openPanel(button) {
  const previous = find("dialog[open]");
  const next =
    button.dataset.next || previous?.querySelector("[name=next]")?.value || "";
  previous?.close();
  const panel = document.getElementById(button.dataset.open);
  panel
    .querySelectorAll("[name=next]")
    .forEach((input) => (input.value = next));
  if (panel.id === "booking") {
    find("#summary").textContent = button.dataset.title;
    panel.querySelector("[name=id]").value = next;
    const times = panel.querySelector("select");
    for (const option of times.options) {
      option.hidden = option.disabled =
        option.value.slice(0, 10) > button.dataset.due ||
        button.dataset.full.split(",").includes(option.value);
    }
    times.selectedIndex = [...times.options].findIndex((o) => !o.disabled);
    find("#confirmVisit").disabled = times.selectedIndex < 0;
    find("#confirmVisit").textContent =
      times.selectedIndex < 0 ? "All times full" : "Confirm booking";
  }
  panel.showModal();
}
all("[data-open]").forEach(
  (button) => (button.onclick = () => openPanel(button)),
);
all("[data-close]").forEach(
  (button) => (button.onclick = () => button.closest("dialog").close()),
);
all("[data-confirm]").forEach(
  (button) => (button.onclick = () => confirm(button.dataset.confirm)),
);
const start = new URLSearchParams(location.search).get("start");
if (start) {
  all("[data-next]")
    .find((button) => button.dataset.next === start)
    ?.click();
  history.replaceState(null, "", "/");
}
if (find("#board")) {
  let filter = "";
  const area = find("#area"),
    group = find("#group");
  function refresh() {
    let count = 0;
    for (const card of all("article")) {
      const data = card.dataset;
      card.hidden = !!(
        (area.value && data.area !== area.value) ||
        (group.value && data.blood !== group.value) ||
        (filter && data[filter] !== "1")
      );
      if (!card.hidden) count++;
    }
    find("#count").textContent = count;
    find("#empty").hidden = count > 0;
  }
  area.onchange = group.onchange = refresh;
  all("[data-filter]").forEach(
    (button) =>
      (button.onclick = () => {
        filter = button.dataset.filter;
        all("[data-filter]").forEach((item) =>
          item.setAttribute("aria-pressed", item === button),
        );
        refresh();
      }),
  );
  find("#reset").onclick = () => {
    group.value = area.value = "";
    find("[data-filter]").click();
  };
  refresh();
}
