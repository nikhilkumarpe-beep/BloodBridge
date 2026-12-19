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

const invite = new URLSearchParams(location.search).get("camp");
if (/^[a-f0-9]{16}$/.test(invite || "")) {
  const login = find('header [data-open="login"]');
  if (login) {
    login.dataset.next = "camp-" + invite;
    login.click();
  } else location.replace("/camps.html#" + invite);
}
