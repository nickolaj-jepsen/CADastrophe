// Progressive enhancement: index search + status count, source-code copy, TOC scroll-spy.

function initIndexFilter() {
  const input = document.querySelector<HTMLInputElement>("[data-filter]");
  const countEl = document.querySelector<HTMLElement>("[data-part-count]");
  const noneEl = document.querySelector<HTMLElement>("[data-none]");
  const items = Array.from(document.querySelectorAll<HTMLElement>(".plate-item"));
  const statusRadios = Array.from(document.querySelectorAll<HTMLInputElement>('input[name="status"]'));
  if (!items.length || (!input && !statusRadios.length)) return;

  const total = items.length;

  const activeStatus = () => statusRadios.find((r) => r.checked)?.value ?? "all";

  function apply() {
    const q = input ? input.value.trim().toLowerCase() : "";
    const status = activeStatus();
    let shown = 0;
    for (const el of items) {
      const hay = el.dataset.search ?? "";
      const printed = el.dataset.printed === "true";
      const st = el.dataset.status ?? "wip";
      let ok = true;
      if (status === "printed") ok = printed;
      else if (status === "wip") ok = !(st === "released" && printed);
      if (ok && q) ok = q.split(/\s+/).every((tok) => hay.includes(tok));
      el.hidden = !ok;
      if (ok) shown += 1;
    }
    if (countEl) countEl.textContent = shown === total ? String(total) : `${shown} of ${total}`;
    if (noneEl) noneEl.hidden = shown > 0;
  }

  if (input) {
    const initialQ = new URLSearchParams(location.search).get("q");
    if (initialQ) input.value = initialQ;
    input.addEventListener("input", apply);
  }
  for (const r of statusRadios) r.addEventListener("change", apply);

  document.addEventListener("keydown", (e) => {
    if (!input) return;
    if (e.key === "/" && document.activeElement !== input) {
      const tag = document.activeElement?.tagName ?? "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      e.preventDefault();
      input.focus();
      input.select();
    } else if (e.key === "Escape" && document.activeElement === input) {
      if (input.value) {
        input.value = "";
        apply();
      } else {
        input.blur();
      }
    }
  });

  apply();
}

function initCopySource() {
  document.querySelectorAll<HTMLButtonElement>("[data-copy-source]").forEach((btn) => {
    const label = btn.querySelector<HTMLElement>("[data-copy-label]") ?? btn;
    const orig = label.textContent;
    let timer: ReturnType<typeof setTimeout> | null = null;
    btn.addEventListener("click", () => {
      const listing = btn.closest(".listing");
      const raw = listing?.querySelector<HTMLTemplateElement>("[data-raw-source]")?.content.textContent;
      const text = raw ?? listing?.querySelector("code")?.textContent ?? "";
      if (!text || !navigator.clipboard) return;
      navigator.clipboard
        .writeText(text)
        .then(() => {
          label.textContent = "Copied";
          btn.setAttribute("data-done", "");
          if (timer) clearTimeout(timer);
          timer = setTimeout(() => {
            label.textContent = orig;
            btn.removeAttribute("data-done");
          }, 1800);
        })
        .catch(() => {});
    });
  });
}

function initTocSpy() {
  const links = Array.from(document.querySelectorAll<HTMLAnchorElement>('.toc a[href^="#"]'));
  if (!links.length || !("IntersectionObserver" in window)) return;
  const targets = links
    .map((a) => {
      const href = a.getAttribute("href");
      const el = href ? document.querySelector<HTMLElement>(href) : null;
      return el ? { a, el } : null;
    })
    .filter((entry): entry is { a: HTMLAnchorElement; el: HTMLElement } => entry !== null);
  if (!targets.length) return;

  let current: HTMLAnchorElement | null = null;
  function setActive(a: HTMLAnchorElement) {
    if (current === a) return;
    current?.removeAttribute("aria-current");
    current = a;
    current.setAttribute("aria-current", "location");
  }

  const visible = new Map<Element, number>();
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) visible.set(entry.target, entry.boundingClientRect.top);
        else visible.delete(entry.target);
      }
      if (!visible.size) return;
      let best: Element | null = null;
      let bestTop = Number.POSITIVE_INFINITY;
      for (const [el, top] of visible.entries()) {
        if (top < bestTop) {
          bestTop = top;
          best = el;
        }
      }
      const match = targets.find((t) => t.el === best);
      if (match) setActive(match.a);
    },
    { rootMargin: "-15% 0px -65% 0px", threshold: 0 },
  );

  for (const t of targets) observer.observe(t.el);
}

initIndexFilter();
initCopySource();
initTocSpy();
