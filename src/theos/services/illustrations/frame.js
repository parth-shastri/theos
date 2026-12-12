// This document always runs inside a sandbox without same-origin permission.
(() => {
  const root = document.getElementById("theos-illustration");
  document.addEventListener(
    "click",
    (event) => {
      if (event.target.closest("a")) event.preventDefault();
    },
    true,
  );
  document.addEventListener("submit", (event) => event.preventDefault(), true);
  let channel = null;
  const measure = () => {
    if (channel)
      parent.postMessage(
        {
          type: "theos-illustration-size",
          channel,
          height: Math.ceil(root.getBoundingClientRect().height),
        },
        "*",
      );
  };
  window.addEventListener("message", (event) => {
    if (
      event.source !== parent ||
      event.data?.type !== "theos-illustration-init"
    )
      return;
    channel = event.data.channel;
    document.documentElement.dataset.theme =
      event.data.theme === "dark" ? "dark" : "light";
    measure();
  });
  new ResizeObserver(measure).observe(root);
  window.__theosLayout = () => {
    const issues = [];
    const rect = (node) => node.getBoundingClientRect();
    const visible = (node) =>
      node.getClientRects().length &&
      getComputedStyle(node).visibility !== "hidden";
    const elements = (selector) =>
      [...root.querySelectorAll(selector)].filter(visible);
    const labels = elements("[data-label]");
    const figures = elements("[data-figure]");
    const controls = elements("button, input, select");
    const overlap = (a, b) =>
      Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
      Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
    const name = (node) =>
      (node.id || node.textContent || node.tagName).trim().slice(0, 80);
    if (!labels.length || !figures.length)
      issues.push(
        "Mark visible labels with data-label and artwork with data-figure.",
      );
    if (document.documentElement.scrollWidth > innerWidth + 1)
      issues.push("Horizontal overflow.");
    if (root.getBoundingClientRect().height > 2400)
      issues.push("Illustration exceeds 2400 pixels in height.");
    if (elements("button:not([data-check-state])").length)
      issues.push("Mark every presentation button with data-check-state.");
    for (const node of [...labels, ...figures, ...controls]) {
      const box = rect(node);
      if (box.left < -1 || box.right > innerWidth + 1 || box.top < -1)
        issues.push("Clipped element: " + name(node));
      if (
        node.scrollWidth > node.clientWidth + 1 &&
        node instanceof HTMLElement
      )
        issues.push("Overflowing text: " + name(node));
      if (
        labels.includes(node) &&
        parseFloat(getComputedStyle(node).fontSize) < 12
      )
        issues.push("Label below 12 pixels: " + name(node));
    }
    for (const figure of figures) {
      const svg = figure.ownerSVGElement;
      if (!svg) continue;
      const box = rect(figure),
        viewport = rect(svg);
      if (
        box.left < viewport.left - 1 ||
        box.right > viewport.right + 1 ||
        box.top < viewport.top - 1 ||
        box.bottom > viewport.bottom + 1
      )
        issues.push("Artwork clipped by its SVG viewport: " + name(figure));
    }
    controls.forEach((control, i) => {
      if (
        matchMedia("(pointer: coarse)").matches &&
        (rect(control).height < 44 || rect(control).width < 44)
      )
        issues.push("Touch target below 44 pixels: " + name(control));
      for (const other of controls.slice(i + 1)) {
        if (overlap(rect(control), rect(other)))
          issues.push("Overlapping controls.");
      }
    });
    labels.forEach((label, i) => {
      for (const other of [...labels.slice(i + 1), ...figures]) {
        if (
          !label.contains(other) &&
          !other.contains(label) &&
          overlap(rect(label), rect(other))
        )
          issues.push("Label overlap: " + name(label) + " / " + name(other));
      }
    });
    for (const connector of elements("[data-connector]")) {
      if (!(connector instanceof SVGGeometryElement)) {
        issues.push("Mark the connector path or line, not its container.");
        continue;
      }
      const length = connector.getTotalLength();
      const matrix = connector.getScreenCTM();
      if (!matrix) continue;
      for (let i = 0; i <= 40; i++) {
        const point = connector
          .getPointAtLength((length * i) / 40)
          .matrixTransform(matrix);
        if (
          labels.some((label) => {
            const box = rect(label);
            return (
              point.x > box.left - 3 &&
              point.x < box.right + 3 &&
              point.y > box.top - 3 &&
              point.y < box.bottom + 3
            );
          })
        ) {
          issues.push("Connector crosses a label.");
          break;
        }
      }
    }
    return {
      issues: [...new Set(issues)].slice(0, 30),
      height: Math.ceil(root.getBoundingClientRect().height),
      labels: labels.length,
      figures: figures.length,
    };
  };
  window.__theosReady = true;
})();
